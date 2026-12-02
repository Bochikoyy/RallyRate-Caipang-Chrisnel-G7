from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.matches.models import Match, MatchParticipant

from .models import Club, ClubEvent, ClubMembership, EventParticipant

User = get_user_model()


class ClubEventAndGeneratorTests(TestCase):
    def setUp(self):
        self.password = "ClubPass123!"
        self.host = User.objects.create_user(
            email="host@clubs.test",
            password=self.password,
            first_name="Chrisnel",
            last_name="Host",
        )
        self.cohost = User.objects.create_user(
            email="cohost@clubs.test",
            password=self.password,
            first_name="Ben",
            last_name="CoHost",
        )
        self.p3 = User.objects.create_user(
            email="p3@clubs.test",
            password=self.password,
            first_name="Cara",
            last_name="Three",
        )
        self.p4 = User.objects.create_user(
            email="p4@clubs.test",
            password=self.password,
            first_name="Dan",
            last_name="Four",
        )
        self.p5 = User.objects.create_user(
            email="p5@clubs.test",
            password=self.password,
            first_name="Eva",
            last_name="Five",
        )

    def test_create_club_join_by_code_and_cohost_permissions(self):
        self.client.force_login(self.host)
        resp = self.client.post(
            reverse("clubs:create"),
            {
                "name": "IT Park Smashers",
                "home_court": "Cebu IT Park Courts",
                "description": "Nightly open play",
                "is_public": False,
            },
        )
        club = Club.objects.get(name="IT Park Smashers")
        self.assertRedirects(resp, reverse("clubs:detail", args=[club.slug]))
        self.assertTrue(club.is_host(self.host))

        # Invite-only club blocks non-members until they use join_code
        self.client.force_login(self.cohost)
        self.assertEqual(self.client.get(reverse("clubs:detail", args=[club.slug])).status_code, 403)

        join_resp = self.client.post(
            reverse("clubs:join_by_code"),
            {"join_code": club.join_code.lower()},
        )
        self.assertRedirects(join_resp, reverse("clubs:detail", args=[club.slug]))
        self.assertTrue(club.is_member(self.cohost))

        # Host promotes Ben to Co-host
        self.client.force_login(self.host)
        ben_mem = club.active_membership_for(self.cohost)
        self.client.post(
            reverse("clubs:update_member_role", args=[club.slug, ben_mem.pk]),
            {"role": ClubMembership.Role.CO_HOST},
        )
        ben_mem.refresh_from_db()
        self.assertEqual(ben_mem.role, ClubMembership.Role.CO_HOST)
        self.assertTrue(club.is_manager(self.cohost))

        # Co-host can access manage page, but CANNOT delete club or change roles
        self.client.force_login(self.cohost)
        self.assertEqual(self.client.get(reverse("clubs:manage", args=[club.slug])).status_code, 200)
        self.assertEqual(self.client.post(reverse("clubs:delete", args=[club.slug])).status_code, 403)

    def test_event_waitlist_balanced_generator_and_host_scoring(self):
        club = Club.objects.create(
            name="Metro Dinkers",
            home_court="Metrosports",
            is_public=True,
            created_by=self.host,
        )
        ClubMembership.objects.create(club=club, user=self.host, role=ClubMembership.Role.HOST)

        # Seed distinct doubles ratings to verify (#1 + #4) vs (#2 + #3) balanced pairing
        for user, rating in [
            (self.host, Decimal("4.200")),
            (self.cohost, Decimal("3.900")),
            (self.p3, Decimal("3.500")),
            (self.p4, Decimal("3.100")),
        ]:
            prof = user.rating_profile
            prof.doubles_rating = rating
            prof.save()

        self.client.force_login(self.host)
        now_str = timezone.localtime().strftime("%Y-%m-%dT%H:%M")
        self.client.post(
            reverse("clubs:event_create", args=[club.slug]),
            {
                "title": "Friday Doubles Night",
                "location": "Court 1",
                "starts_at": now_str,
                "format": ClubEvent.Format.DOUBLES,
                "matchmaking_mode": ClubEvent.MatchmakingMode.BALANCED,
                "courts_count": 1,
                "max_players": 4,
                "notes": "Games to 11",
            },
        )
        event = ClubEvent.objects.get(title="Friday Doubles Night")

        # 3 more join -> reaches cap of 4; 5th player lands on WAITLIST
        for u in (self.cohost, self.p3, self.p4, self.p5):
            self.client.force_login(u)
            self.client.post(reverse("clubs:event_join", args=[club.slug, event.pk]))

        self.assertEqual(
            EventParticipant.objects.get(event=event, user=self.p5).status,
            EventParticipant.Status.WAITLIST,
        )

        # Host clicks Generate Next Round -> pairs (#1 host + #4 p4) vs (#2 cohost + #3 p3)
        self.client.force_login(self.host)
        self.client.post(reverse("clubs:event_generate_matches", args=[club.slug, event.pk]))
        self.assertEqual(event.matches.count(), 1)
        gen_match = event.matches.first()
        self.assertEqual(gen_match.status, Match.Status.SCHEDULED)
        self.assertEqual(gen_match.source, Match.Source.CLUB_EVENT)

        team_a_ids = {p.player_id for p in gen_match.team_a_participants}
        team_b_ids = {p.player_id for p in gen_match.team_b_participants}
        self.assertEqual(team_a_ids, {self.host.id, self.p4.id})
        self.assertEqual(team_b_ids, {self.cohost.id, self.p3.id})

        # Host manually inputs the score -> immediately VERIFIED & ratings updated!
        score_resp = self.client.post(
            reverse("clubs:event_record_score", args=[club.slug, event.pk, gen_match.pk]),
            {"team_a_score": 11, "team_b_score": 4},
        )
        self.assertRedirects(score_resp, reverse("clubs:event_detail", args=[club.slug, event.pk]))
        gen_match.refresh_from_db()
        self.assertEqual(gen_match.status, Match.Status.VERIFIED)
        self.host.rating_profile.refresh_from_db()
        self.assertGreater(self.host.rating_profile.doubles_rating, Decimal("4.200"))

        # Dual leaderboards: Club Leaderboard shows club members; Local shows all 5 players
        club_lb = self.client.get(reverse("clubs:club_leaderboard", args=[club.slug]))
        self.assertEqual(club_lb.status_code, 200)
        self.assertEqual(club_lb.context["scope"], "club")
        self.assertEqual(club_lb.context["player_count"], 5)

        local_lb = self.client.get(reverse("global_leaderboard"))
        self.assertEqual(local_lb.status_code, 200)
        self.assertEqual(local_lb.context["scope"], "local")
        self.assertEqual(local_lb.context["rows"][0]["user_id"], self.host.id)

    def test_fair_rotation_across_unscored_rounds_and_club_delete_cleanup(self):
        club = Club.objects.create(
            name="Rotation Club",
            home_court="Court A",
            is_public=True,
            created_by=self.host,
        )
        ClubMembership.objects.create(club=club, user=self.host, role=ClubMembership.Role.HOST)
        p6 = User.objects.create_user(email="p6@clubs.test", password=self.password, first_name="Faye")

        event = ClubEvent.objects.create(
            club=club,
            title="6-Player Rotation",
            location="Court A",
            format=ClubEvent.Format.DOUBLES,
            matchmaking_mode=ClubEvent.MatchmakingMode.ROUND_ROBIN,
            courts_count=1,
            max_players=8,
            created_by=self.host,
        )
        for u in (self.host, self.cohost, self.p3, self.p4, self.p5, p6):
            EventParticipant.objects.create(event=event, user=u, status=EventParticipant.Status.JOINED)

        # Generate Round 1 (4 players); p5 and p6 sit out
        self.client.force_login(self.host)
        self.client.post(reverse("clubs:event_generate_matches", args=[club.slug, event.pk]))
        r1 = event.matches.get(round_number=1)
        r1_players = {p.player_id for p in r1.participants.all()}
        self.assertEqual(len(r1_players), 4)

        # Generate Round 2 BEFORE scoring Round 1 -> sit-outs MUST rotate in!
        self.client.post(reverse("clubs:event_generate_matches", args=[club.slug, event.pk]))
        r2 = event.matches.get(round_number=2)
        r2_players = {p.player_id for p in r2.participants.all()}
        sat_out_r1 = {self.host.id, self.cohost.id, self.p3.id, self.p4.id, self.p5.id, p6.id} - r1_players
        self.assertTrue(sat_out_r1.issubset(r2_players))

        # Deleting club removes unplayed SCHEDULED matches cleanly without orphans
        self.client.post(reverse("clubs:delete", args=[club.slug]))
        self.assertEqual(Match.objects.filter(status=Match.Status.SCHEDULED).count(), 0)


class ClubPD3HardeningTests(TestCase):
    def setUp(self):
        self.password = "StrongPass123!"
        self.host = User.objects.create_user(
            email="chost@pd3.test", password=self.password, first_name="Host", last_name="One"
        )
        self.member = User.objects.create_user(
            email="cmember@pd3.test", password=self.password, first_name="Member", last_name="Two"
        )
        self.outsider = User.objects.create_user(
            email="coutsider@pd3.test", password=self.password, first_name="Outsider", last_name="Three"
        )
        self.p4 = User.objects.create_user(
            email="cp4@pd3.test", password=self.password, first_name="Player", last_name="Four"
        )
        self.club = Club.objects.create(
            name="Private Hardening Club",
            home_court="Court X",
            is_public=False,
            created_by=self.host,
        )
        ClubMembership.objects.create(club=self.club, user=self.host, role=ClubMembership.Role.HOST)
        ClubMembership.objects.create(club=self.club, user=self.member, role=ClubMembership.Role.MEMBER)

    def test_regular_member_and_outsider_blocked_from_restricted_club_views(self):
        # Outsider blocked from private club detail and leaderboard
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse("clubs:detail", args=[self.club.slug])).status_code, 403)
        self.assertEqual(self.client.get(reverse("clubs:club_leaderboard", args=[self.club.slug])).status_code, 403)

        # Regular member blocked from club management, delete, and creating sessions
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(reverse("clubs:manage", args=[self.club.slug])).status_code, 403)
        self.assertEqual(self.client.post(reverse("clubs:delete", args=[self.club.slug])).status_code, 403)
        self.assertEqual(self.client.get(reverse("clubs:event_create", args=[self.club.slug])).status_code, 403)
        self.assertTrue(Club.objects.filter(pk=self.club.pk).exists())

    def test_event_add_member_rejects_invalid_user_id_and_respects_capacity(self):
        ClubMembership.objects.create(club=self.club, user=self.p4, role=ClubMembership.Role.MEMBER)
        event = ClubEvent.objects.create(
            club=self.club,
            title="Cap 2 Singles",
            location="Court X",
            format=ClubEvent.Format.SINGLES,
            courts_count=1,
            max_players=2,
            created_by=self.host,
        )
        EventParticipant.objects.create(event=event, user=self.host, status=EventParticipant.Status.JOINED)
        EventParticipant.objects.create(event=event, user=self.member, status=EventParticipant.Status.JOINED)

        self.client.force_login(self.host)
        # Non-integer user_id must not crash with HTTP 500
        bad_resp = self.client.post(
            reverse("clubs:event_add_member", args=[self.club.slug, event.pk]),
            {"user_id": "not-a-number"},
        )
        self.assertRedirects(bad_resp, reverse("clubs:event_detail", args=[self.club.slug, event.pk]))

        # Adding a 3rd player when max_players=2 places them on WAITLIST
        cap_resp = self.client.post(
            reverse("clubs:event_add_member", args=[self.club.slug, event.pk]),
            {"user_id": self.p4.pk},
        )
        self.assertRedirects(cap_resp, reverse("clubs:event_detail", args=[self.club.slug, event.pk]))
        p4_ep = EventParticipant.objects.get(event=event, user=self.p4)
        self.assertEqual(p4_ep.status, EventParticipant.Status.WAITLIST)

        # Completed session blocks further additions and round generation
        event.status = ClubEvent.Status.COMPLETED
        event.save(update_fields=["status"])
        gen_resp = self.client.post(
            reverse("clubs:event_generate_matches", args=[self.club.slug, event.pk])
        )
        self.assertRedirects(gen_resp, reverse("clubs:event_detail", args=[self.club.slug, event.pk]))
        self.assertEqual(event.matches.count(), 0)

    def test_event_remove_participant_auto_promotes_waitlist(self):
        ClubMembership.objects.create(club=self.club, user=self.p4, role=ClubMembership.Role.MEMBER)
        event = ClubEvent.objects.create(
            club=self.club,
            title="Waitlist Promotion",
            location="Court X",
            format=ClubEvent.Format.SINGLES,
            courts_count=1,
            max_players=2,
            created_by=self.host,
        )
        EventParticipant.objects.create(event=event, user=self.host, status=EventParticipant.Status.JOINED)
        member_ep = EventParticipant.objects.create(
            event=event, user=self.member, status=EventParticipant.Status.JOINED
        )
        wait_ep = EventParticipant.objects.create(
            event=event, user=self.p4, status=EventParticipant.Status.WAITLIST
        )

        self.client.force_login(self.host)
        self.client.post(
            reverse("clubs:event_remove_participant", args=[self.club.slug, event.pk, member_ep.pk])
        )
        wait_ep.refresh_from_db()
        self.assertEqual(wait_ep.status, EventParticipant.Status.JOINED)

    def test_club_event_form_enforces_bounds_past_date_and_waitlist_exclusion(self):
        from datetime import timedelta
        from django.utils import timezone
        from .forms import ClubEventForm, CustomEventMatchForm

        past_time = (timezone.now() - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
        form = ClubEventForm(
            data={
                "title": "Invalid Session",
                "location": "Court X",
                "starts_at": past_time,
                "format": ClubEvent.Format.DOUBLES,
                "matchmaking_mode": ClubEvent.MatchmakingMode.BALANCED,
                "courts_count": 25,
                "max_players": 200,
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("starts_at", form.errors)
        self.assertIn("courts_count", form.errors)
        self.assertIn("max_players", form.errors)

        # CustomEventMatchForm must exclude waitlisted players
        event = ClubEvent.objects.create(
            club=self.club,
            title="Active Only",
            location="Court X",
            format=ClubEvent.Format.SINGLES,
            courts_count=1,
            max_players=2,
            created_by=self.host,
        )
        EventParticipant.objects.create(event=event, user=self.host, status=EventParticipant.Status.JOINED)
        EventParticipant.objects.create(event=event, user=self.member, status=EventParticipant.Status.WAITLIST)
        custom_form = CustomEventMatchForm(event=event)
        allowed_ids = set(custom_form.fields["team_a_1"].queryset.values_list("id", flat=True))
        self.assertIn(self.host.id, allowed_ids)
        self.assertNotIn(self.member.id, allowed_ids)

    def test_post_only_club_endpoints_reject_get_and_private_pending_redirect(self):
        self.client.force_login(self.host)
        self.assertEqual(self.client.get(reverse("clubs:delete", args=[self.club.slug])).status_code, 405)
        self.assertEqual(self.client.get(reverse("clubs:leave", args=[self.club.slug])).status_code, 405)

        # Outsider submits pending request to private club, then clicks join again -> redirects to hub, not 403
        self.client.force_login(self.outsider)
        first = self.client.post(reverse("clubs:join", args=[self.club.slug]))
        self.assertRedirects(first, reverse("clubs:hub"))
        second = self.client.post(reverse("clubs:join", args=[self.club.slug]))
        self.assertRedirects(second, reverse("clubs:hub"))

    def test_other_user_notification_blocked_and_profile_phone_validation(self):
        from apps.accounts.models import Notification

        notif = Notification.objects.create(
            recipient=self.host,
            actor=self.member,
            category=Notification.Category.CLUB_MEMBER,
            title="Private host notification",
            target_url="/clubs/",
        )
        self.client.force_login(self.outsider)
        self.assertEqual(
            self.client.get(reverse("accounts:notification_open", args=[notif.pk])).status_code,
            404,
        )

        # Invalid phone number rejected server-side on ProfileForm
        bad_profile = self.client.post(
            reverse("accounts:profile"),
            {
                "full_name": "Outsider Three",
                "email": self.outsider.email,
                "phone_number": "abc!!12",
            },
        )
        self.assertEqual(bad_profile.status_code, 200)
        self.assertIn("phone_number", bad_profile.context["form"].errors)

