import datetime
from decimal import Decimal

import pytest
from bs4 import BeautifulSoup
from django.core.exceptions import ValidationError
from django.urls import reverse
from wagtail.models import PageViewRestriction
from wagtail.test.utils.form_data import inline_formset, nested_form_data, streamfield
from wagtail_factories import ImageFactory

from campaigns.models import CampaignIndexPage, CampaignPage
from campaigns.tests.factories import CampaignIndexPageFactory, CampaignPageFactory
from core.models import SiteSettings
from home.models import HomePage, StandardPage

pytestmark = pytest.mark.django_db

TODAY = datetime.date.today()


@pytest.fixture
def campaign_index(home_page):
    return CampaignIndexPageFactory(parent=home_page)


def closed_campaign(parent, **kwargs):
    return CampaignPageFactory(
        parent=parent,
        start_date=TODAY - datetime.timedelta(days=90),
        end_date=TODAY - datetime.timedelta(days=1),
        **kwargs,
    )


class TestPageTreeRules:
    def test_campaign_index_lives_under_the_home_page(self, home_page):
        assert CampaignIndexPage.can_create_at(home_page)

    def test_each_language_s_home_page_has_one_campaign_index(
        self, home_page, campaign_index, nepali_home_page
    ):
        assert not CampaignIndexPage.can_create_at(home_page)
        assert CampaignIndexPage.can_create_at(nepali_home_page)

    def test_campaigns_live_only_under_the_campaign_index(self, home_page, campaign_index):
        assert CampaignPage.can_create_at(campaign_index)
        assert not CampaignPage.can_create_at(home_page)

    def test_campaigns_have_no_child_pages(self, campaign_index):
        campaign = CampaignPageFactory(parent=campaign_index)

        assert CampaignPage.allowed_subpage_models() == []
        assert not StandardPage.can_create_at(campaign)
        assert not HomePage.can_create_at(campaign)


class TestFundraisingProgress:
    @pytest.mark.parametrize(
        ("target", "raised", "expected"),
        [
            ("10000", "2500", 25),
            ("10000", "0", 0),
            ("10000", "15000", 100),
            ("0", "500", None),
            (None, "500", None),
            ("3000", "1000", 33),
        ],
    )
    def test_progress_percent(self, target, raised, expected):
        campaign = CampaignPage(
            target_amount=target and Decimal(target), amount_raised=Decimal(raised)
        )

        assert campaign.progress_percent == expected

    @pytest.mark.parametrize(
        ("target", "expected"),
        [
            (Decimal("1"), True),
            (Decimal("0.50"), True),
            (Decimal("0.49"), False),
            (Decimal("0"), False),
            (None, False),
        ],
    )
    def test_empty_and_what_shows_as_0_mean_no_target(self, target, expected):
        assert CampaignPage(target_amount=target).has_target is expected

    @pytest.mark.parametrize(("raised", "expected"), [("0.50", True), ("0.49", False)])
    def test_what_shows_as_0_is_nothing_raised(self, raised, expected):
        assert CampaignPage(amount_raised=Decimal(raised)).has_raised is expected

    def test_campaign_without_end_date_is_active(self):
        assert CampaignPage(start_date=TODAY, end_date=None).is_active

    def test_campaign_ending_today_is_still_active(self):
        assert CampaignPage(start_date=TODAY, end_date=TODAY).is_active

    def test_campaign_that_has_ended_is_closed(self):
        yesterday = TODAY - datetime.timedelta(days=1)

        assert not CampaignPage(start_date=yesterday, end_date=yesterday).is_active

    def test_end_date_cannot_be_before_start_date(self, campaign_index):
        campaign = CampaignPageFactory.build(
            start_date=TODAY, end_date=TODAY - datetime.timedelta(days=1)
        )

        with pytest.raises(ValidationError) as excinfo:
            campaign.clean()

        assert "end_date" in excinfo.value.message_dict


class TestCampaignPage:
    def test_shows_progress_and_suggested_donations(self, client, campaign_index):
        campaign = CampaignPageFactory(
            parent=campaign_index,
            title="Clean water for Kisumu",
            target_amount=Decimal("10000"),
            amount_raised=Decimal("2500"),
            body=[("heading", {"heading_text": "Why it matters", "size": "h2"})],
        )
        campaign.donation_amounts.create(amount=10, impact="Clean water for one person")
        campaign.donation_amounts.create(amount=250, impact="A hand pump repair")
        campaign.save_revision().publish()

        html = client.get(campaign.url).content.decode()

        assert "Clean water for Kisumu" in html
        assert "Rs 2,500 raised of Rs 10,000" in html
        assert 'style="width: 25%"' in html
        assert "Rs 10<" in html and "Clean water for one person" in html
        assert "Rs 250<" in html and "A hand pump repair" in html
        assert "Why it matters" in html

    def test_donate_button_tells_the_donate_page_which_appeal(
        self, client, site, home_page, campaign_index
    ):
        donate = StandardPage(title="Donate", slug="donate")
        home_page.add_child(instance=donate)
        settings = SiteSettings.for_site(site)
        settings.donate_page = donate
        settings.save()
        campaign = CampaignPageFactory(parent=campaign_index, slug="flood-relief")
        campaign.donation_amounts.create(amount=2500, impact="A hygiene kit for a family")
        campaign.save_revision().publish()

        html = client.get(campaign.url).content.decode()

        assert f'href="{donate.url}?appeal=flood-relief"' in html

    def test_donate_button_on_a_nepali_appeal_goes_to_the_nepali_donate_page(
        self, client, site, home_page, nepali_home_page, campaign_index
    ):
        nepali = nepali_home_page.locale
        donate = StandardPage(title="Donate", slug="donate")
        home_page.add_child(instance=donate)
        donate.save_revision().publish()
        settings = SiteSettings.for_site(site)
        settings.donate_page = donate
        settings.save()
        donate.copy_for_translation(nepali).save_revision().publish()
        campaign = CampaignPageFactory(parent=campaign_index, slug="flood-relief")
        campaign.donation_amounts.create(amount=2500, impact="A hygiene kit for a family")
        campaign.save_revision().publish()
        campaign_index.copy_for_translation(nepali).save_revision().publish()
        nepali_campaign = campaign.copy_for_translation(nepali)
        nepali_campaign.save_revision().publish()

        html = client.get(nepali_campaign.url).content.decode()

        assert 'href="/ne/donate/?appeal=flood-relief"' in html

    def test_donate_button_on_a_nepali_appeal_falls_back_to_the_main_donate_page(
        self, client, site, home_page, nepali_home_page, campaign_index
    ):
        nepali = nepali_home_page.locale
        donate = StandardPage(title="Donate", slug="donate")
        home_page.add_child(instance=donate)
        donate.save_revision().publish()
        settings = SiteSettings.for_site(site)
        settings.donate_page = donate
        settings.save()
        campaign = CampaignPageFactory(parent=campaign_index, slug="flood-relief")
        campaign.donation_amounts.create(amount=2500, impact="A hygiene kit for a family")
        campaign.save_revision().publish()
        campaign_index.copy_for_translation(nepali).save_revision().publish()
        nepali_campaign = campaign.copy_for_translation(nepali)
        nepali_campaign.save_revision().publish()

        html = client.get(nepali_campaign.url).content.decode()

        assert 'href="/donate/?appeal=flood-relief"' in html

    def test_can_preview_the_listing_card(self, campaign_index):
        campaign = CampaignPageFactory(parent=campaign_index, title="Winter appeal")

        assert [mode for mode, _ in campaign.preview_modes] == ["", "card"]
        response = campaign.make_preview_request(preview_mode="card")

        html = response.content.decode()
        assert 'class="card' in html
        assert "Winter appeal" in html

    def test_editor_can_create_a_campaign_with_donation_amounts(self, admin_client, campaign_index):
        url = reverse(
            "wagtailadmin_pages:add", args=("campaigns", "campaignpage", campaign_index.pk)
        )
        data = nested_form_data(
            {
                "title": "Emergency flood appeal",
                "slug": "flood-appeal",
                "summary": "Families have lost their homes.",
                "body": streamfield([]),
                "target_amount": "50000",
                "amount_raised": "0",
                "start_date": TODAY.isoformat(),
                "donation_amounts": inline_formset(
                    [{"amount": "25", "impact": "A hygiene kit for a family"}]
                ),
                "action-publish": "publish",
            }
        )

        response = admin_client.post(url, data)

        assert response.status_code == 302
        campaign = CampaignPage.objects.get(slug="flood-appeal")
        assert campaign.live
        assert campaign.donation_amounts.get().impact == "A hygiene kit for a family"


def text_of(response):
    return BeautifulSoup(response.content, "html.parser").get_text(" ", strip=True)


class TestAnAppealWithoutATarget:
    """It shows what's been raised, with no "of Rs …" and no bar, and nothing at all while that's
    nothing (#305)."""

    @pytest.fixture(params=[None, Decimal("0")], ids=["empty", "0 from before"])
    def without_target(self, request, campaign_index):
        """Makes an appeal without a target. Saving makes a 0 empty, so one is put straight into
        the database, as a row from before can hold it."""

        def make(raised, **kwargs):
            campaign = CampaignPageFactory(
                parent=campaign_index,
                title="Everyday care",
                target_amount=None,
                amount_raised=Decimal(raised),
                **kwargs,
            )
            CampaignPage.objects.filter(pk=campaign.pk).update(target_amount=request.param)
            campaign.refresh_from_db()
            return campaign

        return make

    def places(self, client, campaign):
        """Where its progress shows: its page, its card on the appeals page, the card's preview."""
        return [
            client.get(campaign.url),
            client.get(campaign.get_parent().url),
            campaign.make_preview_request(preview_mode="card"),
        ]

    def test_shows_what_has_been_raised_with_no_bar(self, client, without_target):
        for response in self.places(client, without_target("3000")):
            page = BeautifulSoup(response.content, "html.parser")
            [line] = page.select(".campaign-progress")
            assert line.get_text(strip=True) == "Rs 3,000 raised"
            assert page.find(role="progressbar") is None

    @pytest.mark.parametrize("raised", ["0", "0.49"])
    def test_shows_nothing_while_nothing_is_raised(self, client, without_target, raised):
        for response in self.places(client, without_target(raised)):
            page = BeautifulSoup(response.content, "html.parser")
            assert page.select(".campaign-progress, .progress") == []
            assert "raised" not in text_of(response)

    @pytest.mark.parametrize(("raised", "shown"), [("3000", True), ("0", False)])
    def test_the_same_once_it_has_closed(self, client, without_target, raised, shown):
        campaign = without_target(raised)
        CampaignPage.objects.filter(pk=campaign.pk).update(
            end_date=TODAY - datetime.timedelta(days=1)
        )
        campaign.refresh_from_db()

        page, card, preview = (text_of(place) for place in self.places(client, campaign))

        assert "This appeal closed on" in page
        assert "This appeal has closed." in card
        assert "This appeal has closed." in preview
        for text in (page, card, preview):
            assert ("Rs 3,000 raised" in text) is shown
            assert ("raised" in text) is shown

    def test_the_draft_preview_of_a_removed_target(self, campaign_index):
        campaign = CampaignPageFactory(parent=campaign_index, amount_raised=Decimal("3000"))
        campaign.target_amount = None
        campaign.save_revision()

        draft = campaign.get_latest_revision_as_object()

        for mode in ("", "card"):
            assert "Rs 3,000 raised" in text_of(draft.make_preview_request(preview_mode=mode))

    def test_a_target_put_back_shows_the_bar_again(self, client, without_target):
        campaign = without_target("3000")
        campaign.target_amount = Decimal("6000")
        campaign.save_revision().publish()

        for response in self.places(client, campaign):
            page = BeautifulSoup(response.content, "html.parser")
            assert "Rs 3,000 raised of Rs 6,000" in text_of(response)
            assert page.find(role="progressbar")["aria-valuenow"] == "50"


def admin_input(response, name):
    return BeautifulSoup(response.content, "html.parser").find("input", attrs={"name": name})


class TestAmountsInTheAdmin:
    """Text boxes with a number keypad, not number inputs, whose value a scroll over them
    changes: an editor scrolling the page could change a target or a suggested gift (#97)."""

    def test_target_and_raised_take_the_decimal_keypad(self, client, editor, campaign_index):
        campaign = CampaignPageFactory(parent=campaign_index)
        client.force_login(editor)

        response = client.get(reverse("wagtailadmin_pages:edit", args=[campaign.pk]))

        for name in ("target_amount", "amount_raised"):
            box = admin_input(response, name)
            assert (box["type"], box["inputmode"]) == ("text", "decimal")

    def test_a_suggested_gift_takes_the_number_keypad(self, client, editor, campaign_index):
        campaign = CampaignPageFactory(parent=campaign_index)
        campaign.donation_amounts.create(amount=2500, impact="A hygiene kit for a family")
        campaign.save_revision()
        client.force_login(editor)

        response = client.get(reverse("wagtailadmin_pages:edit", args=[campaign.pk]))

        box = admin_input(response, "donation_amounts-0-amount")
        assert (box["type"], box["inputmode"]) == ("text", "numeric")

    def test_amounts_written_the_way_the_site_shows_them(self, client, editor, campaign_index):
        client.force_login(editor)
        url = reverse(
            "wagtailadmin_pages:add", args=("campaigns", "campaignpage", campaign_index.pk)
        )
        data = nested_form_data(
            {
                "title": "Emergency flood appeal",
                "slug": "flood-appeal",
                "summary": "Families have lost their homes.",
                "body": streamfield([]),
                "target_amount": "1,00,000.50",
                "amount_raised": "25,000",
                "start_date": TODAY.isoformat(),
                "donation_amounts": inline_formset(
                    [{"amount": "2,500", "impact": "A hygiene kit for a family"}]
                ),
            }
        )

        response = client.post(url, data)

        assert response.status_code == 302
        draft = CampaignPage.objects.get(slug="flood-appeal").get_latest_revision_as_object()
        assert (draft.target_amount, draft.amount_raised) == (Decimal("100000.50"), 25000)
        assert draft.donation_amounts.get().amount == 2500

    @pytest.mark.parametrize("target", ["", "0", "0.00", "0.49"])
    def test_an_appeal_without_a_target(self, client, editor, campaign_index, target):
        """Left empty, or typed as 0 or what shows as 0, it's saved as empty (#305)."""
        campaign = CampaignPageFactory(parent=campaign_index)
        client.force_login(editor)
        data = nested_form_data(
            {
                "title": campaign.title,
                "slug": campaign.slug,
                "summary": campaign.summary,
                "body": streamfield([]),
                "target_amount": target,
                "amount_raised": "3,000",
                "start_date": TODAY.isoformat(),
                "donation_amounts": inline_formset([]),
            }
        )

        response = client.post(reverse("wagtailadmin_pages:edit", args=[campaign.pk]), data)

        assert response.status_code == 302
        draft = CampaignPage.objects.get(pk=campaign.pk).get_latest_revision_as_object()
        assert (draft.target_amount, draft.amount_raised) == (None, 3000)

    def test_says_what_an_empty_target_does(self, client, editor, campaign_index):
        campaign = CampaignPageFactory(parent=campaign_index)
        client.force_login(editor)

        response = client.get(reverse("wagtailadmin_pages:edit", args=[campaign.pk]))

        text = BeautifulSoup(response.content, "html.parser").get_text(" ", strip=True)
        assert (
            "Leave empty (or enter 0) for an appeal without a target, such as one that's always "
            "open. It then shows the amount raised, with no progress bar."
        ) in text
        assert "Shown on the appeal. With no target, it's shown once it's above 0." in text

    @pytest.mark.parametrize("target", ["fifty thousand", "-1"])
    def test_still_refuses_what_isnt_an_amount(self, client, editor, campaign_index, target):
        client.force_login(editor)
        url = reverse(
            "wagtailadmin_pages:add", args=("campaigns", "campaignpage", campaign_index.pk)
        )
        data = nested_form_data(
            {
                "title": "Emergency flood appeal",
                "slug": "flood-appeal",
                "summary": "Families have lost their homes.",
                "body": streamfield([]),
                "target_amount": target,
                "amount_raised": "0",
                "start_date": TODAY.isoformat(),
                "donation_amounts": inline_formset([]),
            }
        )

        response = client.post(url, data)

        assert "target_amount" in response.context["form"].errors
        assert not CampaignPage.objects.filter(slug="flood-appeal").exists()


class TestCampaignIndexPage:
    def test_lists_live_campaigns_only(self, client, campaign_index):
        CampaignPageFactory(parent=campaign_index, title="Published appeal")
        CampaignPageFactory(parent=campaign_index, title="Draft appeal", live=False)

        html = client.get(campaign_index.url).content.decode()

        assert "Published appeal" in html
        assert "Draft appeal" not in html

    def test_filters_by_status(self, client, campaign_index):
        CampaignPageFactory(parent=campaign_index, title="Well building")
        closed_campaign(campaign_index, title="Winter appeal 2024")

        def titles(status):
            response = client.get(campaign_index.url, {"status": status})
            return [campaign.title for campaign in response.context["campaigns"]]

        assert titles("active") == ["Well building"]
        assert titles("closed") == ["Winter appeal 2024"]
        assert sorted(titles("nonsense")) == ["Well building", "Winter appeal 2024"]

    @pytest.mark.parametrize(
        ("status", "selected"),
        [(None, "All appeals"), ("active", "Open appeals"), ("closed", "Past appeals")],
    )
    def test_marks_the_selected_filter(self, client, campaign_index, status, selected):
        query = {"status": status} if status else {}
        html = client.get(campaign_index.url, query).content
        filters = BeautifulSoup(html, "html.parser").find("nav", {"aria-label": "Filter appeals"})

        assert [link.text for link in filters.select('a[aria-current="page"]')] == [selected]

    def test_appeal_titles_are_one_level_below_the_page_title(self, client, campaign_index):
        CampaignPageFactory(parent=campaign_index, title="Well building")

        soup = BeautifulSoup(client.get(campaign_index.url).content, "html.parser")

        assert [h2.text for h2 in soup.select(".campaign-card h2")] == ["Well building"]
        assert not soup.select(".campaign-card h3")

    def test_paginates_campaigns(self, client, campaign_index):
        for n in range(CampaignIndexPage.campaigns_per_page + 1):
            CampaignPageFactory(parent=campaign_index, title=f"Appeal {n:02d}")

        first = client.get(campaign_index.url)
        second = client.get(campaign_index.url, {"page": 2})

        assert len(first.context["campaigns"]) == CampaignIndexPage.campaigns_per_page
        assert len(second.context["campaigns"]) == 1

    def test_invalid_page_number_falls_back_to_the_first_page(self, client, campaign_index):
        CampaignPageFactory(parent=campaign_index)

        response = client.get(campaign_index.url, {"page": "abc"})

        assert response.status_code == 200
        assert response.context["campaigns"].number == 1


def test_home_page_features_up_to_three_active_campaigns(client, home_page, campaign_index):
    for n in range(4):
        CampaignPageFactory(parent=campaign_index, title=f"Active appeal {n}")
    closed_campaign(campaign_index, title="Closed appeal")

    response = client.get("/")

    featured = response.context["featured_campaigns"]
    assert len(featured) == 3
    assert all(campaign.is_active for campaign in featured)
    assert "Closed appeal" not in response.content.decode()


class TestPrivateCampaigns:
    """An appeal behind a password or a login is still being prepared, so lists must hide it."""

    @pytest.fixture
    def private_campaigns(self, campaign_index):
        CampaignPageFactory(parent=campaign_index, title="Open public appeal")
        closed_campaign(campaign_index, title="Closed public appeal")
        return [
            CampaignPageFactory(parent=campaign_index, title="Open private appeal"),
            closed_campaign(campaign_index, title="Closed private appeal"),
        ]

    @pytest.fixture(params=[PageViewRestriction.PASSWORD, PageViewRestriction.LOGIN])
    def restricted(self, request, private_campaigns):
        for campaign in private_campaigns:
            PageViewRestriction.objects.create(
                page=campaign, restriction_type=request.param, password="trustees"
            )

    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            ("", ["Closed public appeal", "Open public appeal"]),
            ("active", ["Open public appeal"]),
            ("closed", ["Closed public appeal"]),
        ],
    )
    def test_are_left_out_of_the_appeals_page(
        self, client, campaign_index, restricted, status, expected
    ):
        response = client.get(campaign_index.url, {"status": status})

        assert sorted(campaign.title for campaign in response.context["campaigns"]) == expected
        assert "private appeal" not in response.content.decode()

    def test_are_left_out_of_the_home_page(self, client, home_page, restricted):
        response = client.get("/")

        assert [campaign.title for campaign in response.context["featured_campaigns"]] == [
            "Open public appeal"
        ]
        assert "private appeal" not in response.content.decode()


class TestCardImages:
    def test_cards_offer_small_modern_images_that_load_lazily(self, client, campaign_index):
        photo = ImageFactory(file__width=1600, file__height=900, description="A family at a well")
        CampaignPageFactory(parent=campaign_index, hero_image=photo)

        html = BeautifulSoup(client.get(campaign_index.url).content, "html.parser")

        picture = html.select_one(".campaign-card picture")
        assert [source["type"] for source in picture.find_all("source")] == [
            "image/avif",
            "image/webp",
        ]
        img = picture.img
        assert img["srcset"].count("w, ") == 1  # two widths
        # The <img> keeps its full size, so it fills the card; the browser picks a smaller file.
        assert (img["width"], img["height"]) == ("640", "360")
        assert img["loading"] == "lazy"
        assert img["alt"] == "A family at a well"

    @pytest.mark.parametrize("listing", ["home page", "appeals page"])
    def test_card_images_add_no_query_per_card(self, cold_cache_queries, campaign_index, listing):
        path = "/" if listing == "home page" else campaign_index.url

        CampaignPageFactory(parent=campaign_index, hero_image=ImageFactory())
        with_one_card = cold_cache_queries(path)
        for _ in range(2):
            CampaignPageFactory(parent=campaign_index, hero_image=ImageFactory())

        assert cold_cache_queries(path) == with_one_card
