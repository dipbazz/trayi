"""Appeals and the pledge form in Nepali (#116): the words around the editors' content."""

import datetime
import io

import pytest
from bs4 import BeautifulSoup
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone, translation
from PIL import Image
from wagtail.users.models import UserProfile

from campaigns.forms import PledgeForm
from campaigns.models import Payment, Pledge, StepKind
from campaigns.tests.test_qr import make_code
from campaigns.tests.test_sharing import pledge_in
from campaigns.wagtail_hooks import waited
from core.models import SiteSettings

pytestmark = pytest.mark.django_db


def soup(response):
    return BeautifulSoup(response.content, "html.parser")


def visible_text(response):
    return soup(response).get_text(" ", strip=True)


def translated(page, locale):
    translation_ = page.copy_for_translation(locale)
    translation_.save_revision().publish()
    return translation_


@pytest.fixture
def nepali_donate_page(donate_page, nepali_home_page):
    return translated(donate_page, nepali_home_page.locale)


@pytest.fixture
def nepali_appeal(appeals, nepali_home_page):
    index = translated(appeals, nepali_home_page.locale)
    flood_relief = appeals.get_children().get(slug="flood-relief").specific
    return translated(flood_relief, index.locale)


class TestEnglishIsUnchanged:
    def test_the_pledge_form_stays_english(self, client, donate_page):
        text = visible_text(client.get(donate_page.url))

        assert "How much would you like to give?" in text
        assert "Other amount" in text
        assert "Send my pledge" in text

    def test_the_labels_the_form_words_itself_match_the_model_s_wording(self):
        form = PledgeForm.base_fields

        assert str(form["frequency"].label) == "How often"
        assert str(form["email"].label) == "Email address"
        assert str(form["postcode"].label) == "Postcode or postal code"


class TestAppealsInNepali:
    def test_the_donate_button_in_nepali(self, client, nepali_home_page, donate_page, home_page):
        settings = SiteSettings.for_site(home_page.get_site())
        settings.donate_page = donate_page
        settings.save()

        assert ">दान दिनुहोस्</a>" in client.get("/ne/").content.decode()

    def test_the_appeals_list_in_nepali(self, client, nepali_appeal):
        text = visible_text(client.get(nepali_appeal.get_parent().url))

        assert "सबै अपिलहरू" in text
        assert "खुला अपिलहरू" in text
        assert "विगतका अपिलहरू" in text
        assert "All appeals" not in text

    def test_amounts_keep_their_lakh_grouping(self, client, nepali_appeal):
        nepali_appeal.target_amount = 4687500
        nepali_appeal.amount_raised = 100000
        nepali_appeal.save_revision().publish()

        response = client.get(nepali_appeal.url)

        assert "Rs 46,87,500 मध्ये Rs 1,00,000 जम्मा भयो" in visible_text(response)
        assert 'aria-label="कोष सङ्कलनको प्रगति"' in response.content.decode()

    def test_an_appeal_without_a_target(self, client, nepali_appeal):
        nepali_appeal.target_amount = None
        nepali_appeal.amount_raised = 3000
        nepali_appeal.save_revision().publish()

        for url in (nepali_appeal.url, nepali_appeal.get_parent().url):
            page = soup(client.get(url))
            lines = [line.get_text(strip=True) for line in page.select(".campaign-progress")]
            assert "Rs 3,000 जम्मा भयो" in lines
            assert "raised" not in page.get_text()

    def test_an_appeal_without_a_target_and_nothing_raised(self, client, nepali_appeal):
        nepali_appeal.target_amount = None
        nepali_appeal.amount_raised = 0
        nepali_appeal.save_revision().publish()

        assert "जम्मा भयो" not in visible_text(client.get(nepali_appeal.url))

    def test_the_gift_page_of_an_appeal_without_a_target(
        self, client, nepali_donate_page, nepali_appeal
    ):
        nepali_appeal.target_amount = None
        nepali_appeal.amount_raised = 3000
        nepali_appeal.save_revision().publish()
        gift = pledge_in("paid", nepali_donate_page, nepali_appeal)

        page = soup(client.get(f"{nepali_donate_page.url}gifts/{gift.gift_code}/"))

        progress = page.find(class_="campaign-progress")
        assert progress.get_text(strip=True) == "यो अपिलमा Rs 3,000 जम्मा भयो"

    def test_an_appeal_s_closing_date_in_nepali(self, client, nepali_appeal):
        nepali_appeal.end_date = nepali_appeal.start_date.replace(year=2099)
        nepali_appeal.save_revision().publish()

        text = visible_text(client.get(nepali_appeal.url))

        assert "मा बन्द हुन्छ" in text
        assert "closes" not in text

    def test_a_closed_appeal_card_in_nepali(self, client, appeals, nepali_home_page):
        index = translated(appeals, nepali_home_page.locale)
        last_year = appeals.get_children().get(slug="last-year").specific
        translated(last_year, index.locale)

        assert "यो अपिल बन्द भइसकेको छ।" in visible_text(client.get(index.url, {"status": "closed"}))


class TestThePledgeFormInNepali:
    def test_labels_and_choices(self, client, nepali_donate_page):
        text = visible_text(client.get(nepali_donate_page.url))

        for nepali in [
            "तपाईं कति दान दिन चाहनुहुन्छ?",
            "अन्य रकम",
            "कति पटक",
            "एक पटक",
            "मासिक",
            "मोबाइल नम्बर",
            "वैकल्पिक",
            "तपाईंको पुरा नाम",
            "इमेल ठेगाना",
            "हुलाक कोड",
            "तपाईंका रोजाइहरू",
            "मेरो प्रतिबद्धता पठाउनुहोस्",
        ]:
            assert nepali in text
        for english in ["How much", "Other amount", "One-off", "optional", "Send my pledge"]:
            assert english not in text

    def test_the_own_amount_names_the_currency_in_nepali(self, client, nepali_donate_page):
        assert "तपाईंको आफ्नै रकम (Rs)" in visible_text(client.get(nepali_donate_page.url))

    def test_the_character_count_is_worded_in_nepali(self, client, nepali_donate_page):
        message = soup(client.get(nepali_donate_page.url)).find("textarea", {"name": "message"})

        # charity.js fills in the numbers.
        assert message["data-count-text"] == "{typed}/{limit} अक्षर"
        assert "{left}" in message["data-left-text"]
        assert "{limit}" in message["data-full-text"]

    def test_the_phone_countries_stay_in_english(self, client, nepali_donate_page):
        options = soup(client.get(nepali_donate_page.url)).select("#id_phone_country option")

        assert options[0].text == "Nepal (+977)"
        assert "United Kingdom (+44)" in [option.text for option in options]

    def test_errors(self, client, nepali_donate_page):
        response = client.post(nepali_donate_page.url, {"amount": "", "phone_country": "NP"})
        text = visible_text(response)

        assert "कृपया आफ्नो प्रतिबद्धता जाँच्नुहोस्" in text
        assert "रकम छान्नुहोस् वा आफ्नै रकम लेख्नुहोस्।" in text
        assert "आफ्नो नाम लेख्नुहोस्।" in text
        assert "आफ्नो इमेल ठेगाना लेख्नुहोस्।" in text
        assert "Please check" not in text
        assert "Enter your" not in text
        assert soup(response).title.get_text(strip=True).startswith("त्रुटि: ")

    def test_a_choice_of_two_amounts_is_refused_in_nepali(self, client, nepali_donate_page):
        response = client.post(
            nepali_donate_page.url,
            {"amount": "2500", "other_amount": "300", "phone_country": "NP"},
        )

        assert "दुवै होइन।" in visible_text(response)

    def test_a_mobile_number_error(self, client, nepali_donate_page):
        response = client.post(
            nepali_donate_page.url,
            {"amount": "2500", "frequency": "monthly", "phone": "123", "phone_country": "NP"},
        )

        assert "मोबाइल नम्बर लेख्नुहोस्, जस्तै" in visible_text(response)

    def test_django_s_own_errors_are_in_nepali_too(self, nepali_donate_page):
        form = PledgeForm(
            {"message": "x" * 1001},
            page=nepali_donate_page,
            currency="NPR",
            phone_country="NP",
        )

        with translation.override("ne"):
            form.is_valid()
            error = str(form.errors["message"][0])

        assert "1000" in error
        assert "Ensure" not in error

    def test_the_thank_you_page(self, client, nepali_donate_page):
        response = client.post(
            nepali_donate_page.url,
            {
                "amount": "2500",
                "frequency": "one-off",
                "name": "Sita Sharma",
                "email": "sita@example.com",
                "phone_country": "NP",
            },
            follow=True,
        )

        assert Pledge.objects.count() == 1
        assert soup(response).h1.text == "धन्यवाद"


class TestThePledgeModelStaysEnglishForTheAdmin:
    def test_labels_and_help_texts(self):
        with translation.override("ne"):
            assert Pledge._meta.get_field("frequency").verbose_name == "how often"
            assert str(Pledge._meta.get_field("address").help_text).startswith("House or ward")


class TestPayingInNepali:
    """How paying works, and the pay page (#93), in the reader's language."""

    def test_the_form_says_no_payment_is_taken_online_in_nepali(
        self, client, nepali_donate_page, settings
    ):
        settings.PAYMENT_KEYS = {}

        assert "यो वेबसाइटमा अहिलेसम्म भुक्तानी लिइँदैन।" in visible_text(
            client.get(nepali_donate_page.url)
        )

    def test_the_form_names_the_providers_in_nepali(
        self, client, site, nepali_donate_page, settings
    ):
        settings.PAYMENT_KEYS = {
            "ESEWA_PRODUCT_CODE": "EPAYTEST",
            "ESEWA_SECRET_KEY": "s",
            "KHALTI_SECRET_KEY": "k",
        }
        site_settings = SiteSettings.for_site(site)
        site_settings.phone = "+977 1-4567890"
        site_settings.takes_gifts_in_person = True
        site_settings.save()

        text = visible_text(client.get(nepali_donate_page.url))

        assert "तपाईं eSewa वा Khalti बाट, वा आफैं आएर भुक्तानी गर्न सक्नुहुन्छ।" in text
        assert "भुक्तानीतर्फ जानुहोस्" in text

    def test_the_pay_page_is_in_nepali(self, client, nepali_donate_page, fake_provider):
        pledge = Pledge.objects.create(
            page=nepali_donate_page, amount=2500, currency="NPR", name="सीता", email="s@example.com"
        )

        text = visible_text(client.get(f"{nepali_donate_page.url}pay/{pledge.reference}/online/"))

        assert "Fake Pay बाट तिर्नुहोस्" in text
        assert "यहाँ अनलाइन भुक्तानी परीक्षण मोडमा छ: कुनै पैसा लिइने छैन।" in text
        assert "9800000001" not in text  # the test accounts are in the docs, not here
        assert "जहाँ सबैभन्दा बढी आवश्यक छ" in text

    def test_the_form_names_one_provider_in_nepali(self, client, nepali_donate_page, settings):
        settings.PAYMENT_KEYS = {"KHALTI_SECRET_KEY": "k"}

        text = visible_text(client.get(nepali_donate_page.url))

        assert "यो फारम पठाएपछि तपाईं Khalti बाट भुक्तानी गर्न सक्नुहुन्छ।" in text

    def test_the_choices_and_paying_in_person_are_in_nepali(
        self, client, site, nepali_donate_page, fake_provider
    ):
        site_settings = SiteSettings.for_site(site)
        site_settings.phone = "+977 1-4567890"
        site_settings.takes_gifts_in_person = True
        site_settings.save()
        pledge = Pledge.objects.create(
            page=nepali_donate_page, amount=2500, currency="NPR", name="सीता", email="s@example.com"
        )
        pay = f"{nepali_donate_page.url}pay/{pledge.reference}/"

        choices = visible_text(client.get(pay))
        in_person = visible_text(client.get(pay + "in-person/"))
        later = visible_text(client.get(pay + "later/"))

        assert "तपाईंको दान भुक्तानी गर्नुहोस्" in choices
        assert "तपाईंको प्रतिबद्धता सुरक्षित भयो।" in choices
        assert "तपाईं कसरी भुक्तानी गर्न चाहनुहुन्छ?" in choices
        assert "प्रतिबद्धता नम्बर" in choices
        assert "आफैं आएर भुक्तानी गर्नुहोस्" in in_person
        assert "भुक्तानी कसरी गर्ने भनेर मिलाउन हामीलाई फोन गर्नुहोस्:" in in_person
        assert "रसिद माग्नुहोस्।" in in_person
        assert "अहिले भुक्तानी गर्न तयार हुनुहुन्न?" in later
        assert "अर्को तरिकाले भुक्तानी गर्नुहोस्" in later


class TestTheQRPageInNepali:
    @pytest.fixture
    def qr_page(self, client, nepali_donate_page):
        from campaigns.models import Pledge
        from campaigns.tests.test_qr import make_code

        make_code("eSewa", account_name="BRIGHTWELL WATER")
        pledge = Pledge.objects.create(
            page=nepali_donate_page,
            amount=2500,
            currency="NPR",
            name="Sita Sharma",
            email="sita@example.com",
        )
        return client.get(f"{nepali_donate_page.url}pay/{pledge.reference}/qr/")

    def test_is_in_nepali_with_no_english_left(self, qr_page):
        text = visible_text(qr_page)

        for nepali in [
            "हाम्रो QR कोड स्क्यान गर्नुहोस्",
            "रकम",
            "QR कोड सेभ गर्नुहोस्",
            "QR कोड सेभ गर्न वा स्क्यान गर्न मद्दत चाहियो?",
            "चरण २ मा जानुहोस्",
        ]:
            assert nepali in text
        for english in ["Save QR code", "Scan our QR code", "Go to step 2"]:
            assert english not in text

    def test_step_2_is_in_nepali_with_no_english_left(self, client, qr_page):
        text = visible_text(client.get(qr_page.wsgi_request.path + "paid/"))

        for nepali in ["मैले भुक्तानी गरें", "यहाँ हामीलाई बताउनुहोस्", "रसिदको स्क्रिनसट"]:
            assert nepali in text
        for english in ["I've paid", "Tell us here", "Screenshot", "or both", "up to 5 MB"]:
            assert english not in text

    def test_step_2_names_the_transaction_id_as_the_receipt_does(self, client, qr_page):
        # Nepali wallets' receipts are in English, so the ID keeps its English name.
        step_2 = qr_page.wsgi_request.path + "paid/"
        text = visible_text(client.get(step_2))
        errors = visible_text(client.post(step_2, {"transaction_id": " "}))

        assert "लेनदेन आईडी" not in text + errors
        assert "Transaction ID वा Transaction Code प्रतिलिपि गरेर यहाँ राख्नुहोस्।" in text
        assert "तल Transaction ID जाँच्नुहोस्।" in errors
        assert "Transaction ID लेख्नुहोस्, वा रसिदको स्क्रिनसट थप्नुहोस्।" in errors

    def test_the_checking_page_is_in_nepali_with_no_english_left(self, client, qr_page, site):
        from campaigns.models import QRCode

        site_settings = SiteSettings.for_site(site)
        site_settings.phone = "+977 1-4567890"
        site_settings.save()
        step_2 = qr_page.wsgi_request.path + "paid/"
        client.post(step_2, {"code": QRCode.objects.get().pk, "transaction_id": "TXN-8841"})

        response = client.get(step_2, follow=True)
        text = visible_text(response)
        pledge = Pledge.objects.get()

        assert response.redirect_chain[-1][0].endswith("/checking/")
        for nepali in [
            "धन्यवाद।",
            "तपाईंले पठाउनुभएको Transaction ID TXN-8841 हो।",
            "केही प्रश्न छ?",
            pledge.display_number(),
        ]:
            assert nepali in text
        for english in ["Thank you", "Questions?", "Call us"]:
            assert english not in text

    @pytest.mark.parametrize(
        ("transaction_id", "said"),
        [
            ("", "तपाईंले रसिदको स्क्रिनसट पठाउनुभएको छ।"),
            ("TXN-8841", "तपाईंले Transaction ID TXN-8841 र रसिदको स्क्रिनसट पठाउनुभएको छ।"),
        ],
    )
    def test_the_checking_page_says_a_screenshot_was_sent_in_nepali(
        self, client, qr_page, transaction_id, said
    ):
        from campaigns.models import QRCode

        saved = io.BytesIO()
        Image.new("RGB", (100, 200), "white").save(saved, format="PNG")
        step_2 = qr_page.wsgi_request.path + "paid/"
        client.post(
            step_2,
            {
                "code": QRCode.objects.get().pk,
                "transaction_id": transaction_id,
                "receipt": SimpleUploadedFile("receipt.png", saved.getvalue()),
            },
        )

        text = visible_text(client.get(step_2, follow=True))

        assert said in text
        assert "screenshot" not in text

    def test_names_the_copy_buttons_in_nepali(self, qr_page):
        labels = [b["aria-label"] for b in soup(qr_page).select("button[data-copy-value]")]

        assert labels[0] == "रकम प्रतिलिपि गर्नुहोस्"


# The consent to show a gift (#100), in Nepali as a whole sentence: the gift's page and the recent
# supporters list may show no more than it says.
SHOW_GIFT_HELP_NE = (
    "तपाईंले भुक्तानी गरेको कुरा हामीलाई बताएपछि, हामी तपाईंको नाम, अपिल र मिति तपाईंले साझा गर्न "
    "सक्ने एउटा पृष्ठमा र हालका सहयोगीहरूको सूचीमा देखाउनेछौं; रकम भने तपाईंको दान हामीले पाएपछि "
    "मात्र देखाइनेछ। तपाईंको अरू कुनै जानकारी देखाइने छैन।"
)


class TestSharingInNepali:
    """The consent, the share section and the gift's page for friends (#100)."""

    @pytest.fixture(autouse=True)
    def charity(self, site):
        site.site_name = "Brightwell"
        site.save()

    @pytest.fixture
    def gift(self, nepali_donate_page):
        from campaigns.tests.test_sharing import pledge_in

        return pledge_in("paid", nepali_donate_page)

    def test_the_pledge_forms_consent(self, client, nepali_donate_page):
        assert SHOW_GIFT_HELP_NE in visible_text(client.get(nepali_donate_page.url))

    def test_the_share_section_with_no_english_left(self, client, nepali_donate_page, gift):
        response = client.get(f"{nepali_donate_page.url}pay/{gift.reference}/")
        text = visible_text(response)

        for nepali in [
            "अरूले पनि सहयोग गर्न सक्छन्",
            "हाम्रो कामलाई अझै सहयोग चाहिएको छ। तपाईंले साथीहरूलाई भन्नुभयो भने, उनीहरूको दानले "
            "पनि सहयोग गर्न सक्छ।",
            "मेरो दान यस वेबसाइटमा देखाउनुहोस्",
            SHOW_GIFT_HELP_NE,
            "सुरक्षित गर्नुहोस्",
            "साथीहरूलाई भन्नुहोस्",
            "व्हाट्सएप",
            "फेसबुक",
        ]:
            assert nepali in text
        for english in ["Others can help too", "Tell your friends", "Save", "Show my gift"]:
            assert english not in text

    def test_the_message_friends_get(self, client, nepali_donate_page, gift):
        response = client.get(f"{nepali_donate_page.url}pay/{gift.reference}/")

        share = soup(response).find("button", attrs={"data-share": True})
        assert share["data-share-text"] == (
            "मैले भर्खरै Brightwell लाई दान दिएँ। उनीहरूलाई अझै सहयोग चाहिएको छ। सक्नुहुन्छ भने, "
            "तपाईं पनि दान दिन सक्नुहुन्छ:"
        )

    def test_the_gifts_page_with_no_english_left(self, client, nepali_donate_page, gift):
        text = visible_text(client.get(f"{nepali_donate_page.url}gifts/{gift.gift_code}/"))

        assert "Asha Gurung ले Brightwell लाई सहयोग गर्दै हुनुहुन्छ" in text
        assert "मा Rs 2,500 दान दिनुभयो" in text
        assert "दान दिनुहोस्" in text
        for english in ["is supporting", "Gave", "Give"]:
            assert english not in text

    def test_a_gift_given_in_english_reads_in_nepali(
        self, client, donate_page, nepali_donate_page, nepali_appeal
    ):
        """Friends who switch language keep the gift, and read its appeal in their language."""
        from campaigns.tests.test_sharing import pledge_in

        nepali_appeal.title = "बाढी राहत"
        nepali_appeal.save_revision().publish()
        gift = pledge_in("paid", donate_page, nepali_appeal.get_translation(donate_page.locale))

        page = soup(client.get(f"{nepali_donate_page.url}gifts/{gift.gift_code}/"))

        assert page.h1.get_text(strip=True) == "Asha Gurung ले बाढी राहत मा सहयोग गर्दै हुनुहुन्छ"

    def test_the_language_switcher_keeps_the_gift(self, client, donate_page, nepali_donate_page):
        from campaigns.tests.test_sharing import pledge_in

        gift = pledge_in("paid", donate_page)
        path = f"gifts/{gift.gift_code}/"

        page = soup(client.get(f"{donate_page.url}{path}"))

        switcher = {a["hreflang"]: a["href"] for a in page.select(".language-switcher a")}
        assert switcher == {
            "en": f"{donate_page.url}{path}",
            "ne": f"{nepali_donate_page.url}{path}",
        }
        alternates = {
            link["hreflang"]: link["href"] for link in page.find_all("link", hreflang=True)
        }
        assert alternates["ne"] == f"http://localhost{nepali_donate_page.url}{path}"
        assert alternates["x-default"] == f"http://localhost{donate_page.url}{path}"


class TestOverTheLimitInNepali:
    """What a supporter sees after one try too many (#226), in Nepali."""

    @pytest.fixture(autouse=True)
    def no_tries_left(self, settings, monkeypatch):
        settings.LIMITS_WINDOW = 300
        monkeypatch.setattr("core.limits.wait_seconds", lambda: 300)
        settings.LIMITS = dict.fromkeys(settings.LIMITS, 0)

    @pytest.fixture
    def pledge(self, nepali_donate_page):
        return Pledge.objects.create(
            page=nepali_donate_page,
            amount=2500,
            currency="NPR",
            name="Sita Sharma",
            email="sita@example.com",
        )

    def test_the_pledge_form_s_notice(self, client, nepali_donate_page):
        from campaigns.tests.test_pay import VALID

        response = client.post(nepali_donate_page.url, {**VALID, "appeal": ""})
        text = visible_text(response)

        assert response.status_code == 429
        assert "तपाईंको प्रतिबद्धता अझै पठाइएको छैन" in text
        assert (
            "तपाईंको इन्टरनेट जडानबाट भर्खरै धेरै प्रयास भएका छन्। 5 मिनेट पर्खनुहोस्, अनि फेरि "
            "मेरो प्रतिबद्धता पठाउनुहोस् थिच्नुहोस्। तपाईंका जवाफहरू यहीँ छन्।"
        ) in text
        assert "a lot of tries" not in text

    def test_the_qr_notice(self, client, nepali_donate_page, pledge):
        from campaigns.tests.test_qr import make_code

        code = make_code("eSewa", account_name="BRIGHTWELL WATER")
        response = client.post(
            f"{nepali_donate_page.url}pay/{pledge.reference}/qr/paid/",
            {"code": code.pk, "transaction_id": "TXN-8841"},
        )
        text = visible_text(response)

        assert response.status_code == 429
        assert (
            "हामीले तपाईंको सन्देश अझै पाएका छैनौं: तपाईंको इन्टरनेट जडानबाट भर्खरै धेरै प्रयास "
            "भएका छन्। 5 मिनेट पर्खनुहोस्, अनि स्क्रिनसट पठाउँदै हुनुहुन्छ भने त्यसलाई फेरि "
            "छान्नुहोस्, र मैले भुक्तानी गरें थिच्नुहोस्।"
        ) in text
        assert "तपाईंको खाताबाट पैसा गइसकेको छ भने फेरि भुक्तानी नगर्नुहोस्।" in text
        assert "a lot of tries" not in text

    def test_the_wait_page(self, client, nepali_donate_page, pledge, fake_provider):
        payment = pledge.start_payment("fakepay", live=False)
        payment.add_step(StepKind.CAME_BACK)  # the first time back is always asked

        response = client.get(f"{nepali_donate_page.url}payment/{payment.reference}/")
        text = visible_text(response)

        assert response.status_code == 429
        assert soup(response).h1.get_text() == "कृपया 5 मिनेट पर्खनुहोस्"
        assert (
            "तपाईंको इन्टरनेट जडानबाट भर्खरै धेरै प्रयास भएका छन्। पर्खिसकेपछि आफ्नो प्रतिबद्धतामा फर्कनुहोस्।"
        ) in text
        assert soup(response).find("a", string="आफ्नो प्रतिबद्धतामा फर्कनुहोस्")
        assert "Please wait" not in text and "Back to your pledge" not in text
        countdown = soup(response).select_one("[data-countdown]")
        assert countdown.select_one("[data-countdown-left]").get_text().strip() == "बाँकी समय:"
        done = countdown.select_one("[data-countdown-done]")
        assert done["data-done-text"] == "अब फेरि प्रयास गर्न सक्नुहुन्छ।"


class TestPaymentsToConfirmInNepali:
    """The dashboard's Payments to confirm panel, for a team member whose admin is in Nepali
    (#383). The pledge's own page stays English for now (#386)."""

    @pytest.fixture
    def team(self, client, moderator):
        profile = UserProfile.get_for_user(moderator)
        profile.preferred_language = "ne"
        profile.save()
        client.force_login(moderator)
        return client

    def test_a_payment_waiting(self, team, donate_page):
        pledge = Pledge.objects.create(
            page=donate_page, amount=2500, currency="NPR", name="Sita", email="sita@example.com"
        )
        payment = pledge.claim_paid(make_code("eSewa"), "TXN-8841")
        Payment.objects.filter(pk=payment.pk).update(
            created_at=timezone.now() - datetime.timedelta(days=2, minutes=5)
        )

        text = visible_text(team.get(reverse("wagtailadmin_home")))

        assert "पुष्टि गर्न बाँकी भुक्तानी (1)" in text
        assert "Rs 2,500 · eSewa · Sita · 2 दिन अघि" in text
        assert "Payments to confirm" not in text and "days ago" not in text

    def test_nothing_waiting(self, team, site):
        make_code("eSewa")

        text = visible_text(team.get(reverse("wagtailadmin_home")))

        assert "पुष्टि गर्न बाँकी भुक्तानी" in text
        assert (
            "पुष्टि गर्नुपर्ने केही छैन। कुनै सहयोगीले QR बाट भुक्तानी गरेँ भनेपछि, उहाँको भुक्तानी यहाँ देखिन्छ।"
        ) in text

    @pytest.mark.parametrize(
        ("ago", "said"),
        [
            (datetime.timedelta(minutes=20), "एक घण्टाभन्दा कम समय अघि"),
            (datetime.timedelta(hours=3), "3 घण्टा अघि"),
            (datetime.timedelta(days=1), "1 दिन अघि"),
        ],
    )
    def test_how_long_ago(self, ago, said):
        now = timezone.now()

        with translation.override("ne"):
            assert waited(now - ago, now) == said
