import uuid
from dataclasses import dataclass

from django import forms
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext, gettext_lazy

from campaigns.models import RECEIPT_MAX_PIXELS, RECEIPT_WIDTH, Frequency, PaymentStatus, Pledge
from core.copy_id import CopyIdField
from core.images import clean_image
from core.money import CURRENCIES, format_money
from core.number_fields import WholeNumberField
from core.phone import PhoneWithCountryMixin, normalise_mobile
from core.textarea import TextareaField

NEEDED_MOST = gettext_lazy("Wherever it's needed most")
CHOOSE_AN_AMOUNT = gettext_lazy("Choose an amount or enter your own.")
OTHER = "other"
# The most a pledge can be for, and so the most the team can mark received for one: more than
# any gift made through a form (a bigger one is arranged with the charity), so a typing slip
# like an extra zero is refused.
MAX_AMOUNT = 999_999
# The supporter's consent to their gift being shown, in the same words on the pledge form and the
# thank-you page's box. The gift's page (#100) and the recent supporters list (#99) must show no
# more than it promises, and no sooner (campaigns/sharing.py).
SHOW_GIFT_LABEL = gettext_lazy("Show my gift on this website")
SHOW_GIFT_HELP = gettext_lazy(
    "Once you've told us you've paid, we'll show your name, the appeal and the date on a page you "
    "can share, and in our list of recent supporters; the amount once your gift reaches us. "
    "Nothing else about you is shown."
)


@dataclass(frozen=True)
class AmountLabel:
    """A suggested amount's label, kept in parts so the template can lay them out.

    Not a tuple: Django would read a tuple label as a group of choices.
    """

    amount: str
    impact: str = ""

    def __str__(self):
        return f"{self.amount}: {self.impact}" if self.impact else self.amount


class PledgeForm(PhoneWithCountryMixin, forms.ModelForm):
    """A pledge to give, saved as a Pledge. No payment is taken.

    Fields and choices come from the Pledge model; this form adds how the page asks for them: the
    amount cards, the supporter's own amount and the phone country (the mixin's, shared with the
    Contact form). Everything a supporter reads
    is worded here, in the language they're reading, so the model's English stays for the admin.
    """

    # Adds "(optional)" to the labels of fields marked show_optional in __init__.
    template_name_label = "campaigns/forms/label.html"

    # Not required: typing your own amount without choosing "Other amount" is enough (clean()).
    amount = forms.ChoiceField(
        required=False,
        widget=forms.RadioSelect,
        error_messages={"invalid_choice": CHOOSE_AN_AMOUNT},
    )
    # A text box, not type="number" (core/number_fields.py), with the number keypad.
    other_amount = WholeNumberField(
        required=False,
        max_value=MAX_AMOUNT,
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
    )
    # A one-time ID for this copy of the form: sending the same copy again updates its pledge
    # instead of adding a second one. Going back from the thank-you page can reload the page with
    # a new ID, so charity.js puts back the ID that was sent (data-copy-id).
    submission_id = CopyIdField()

    # The page's order, which the template sets field by field: the error summary lists the
    # mistakes in it, so they read top to bottom like the form.
    field_order = [
        "amount",
        "other_amount",
        "frequency",
        "phone_country",
        "phone",
        "appeal",
        "message",
        "name",
        "email",
        "address",
        "postcode",
        "email_updates",
        "show_on_website",
    ]

    class Meta:
        model = Pledge
        fields = [
            "frequency",
            "phone",
            "appeal",
            "message",
            "name",
            "email",
            "address",
            "postcode",
            "email_updates",
            "show_on_website",
        ]
        widgets = {
            "frequency": forms.RadioSelect,
            "name": forms.TextInput(attrs={"autocomplete": "name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "address": forms.Textarea(attrs={"rows": 3, "autocomplete": "street-address"}),
            "postcode": forms.TextInput(attrs={"autocomplete": "postal-code"}),
            # TextareaField adds the character count.
            "message": forms.Textarea(attrs={"rows": 3}),
        }
        field_classes = {"message": TextareaField}
        # The model's names head the admin's columns; donors are asked in their own words.
        labels = {
            "frequency": gettext_lazy("How often"),
            "name": gettext_lazy("Your name"),
            "email": gettext_lazy("Email address"),
            "appeal": gettext_lazy("Which appeal would you like to support?"),
            # Under its "Mobile number (optional)" legend.
            "phone": gettext_lazy("Number"),
            "address": gettext_lazy("Address"),
            "postcode": gettext_lazy("Postcode or postal code"),
            "message": gettext_lazy("A message with your gift"),
            "email_updates": gettext_lazy(
                "Email me stories from our projects and appeals that need help"
            ),
            "show_on_website": SHOW_GIFT_LABEL,
        }
        help_texts = {
            "message": gettext_lazy(
                "For example, if you're giving in memory of someone. Only our team will read it."
            ),
            "address": gettext_lazy(
                "House or ward number, street or tole, town or municipality, district."
            ),
            # The supporter's consents. Each says exactly what they agree to.
            "email_updates": gettext_lazy("You can ask us to stop at any time."),
            "show_on_website": SHOW_GIFT_HELP,
            # The supporter's consent to the monthly reminder (#90): keep its purpose this clear.
            "phone": gettext_lazy(
                "We'll only use this to send you a monthly reminder on WhatsApp, or by text "
                "message if you're in Nepal and not on WhatsApp."
            ),
        }
        # Each error says which field it's about, because the summary at the top lists them all.
        error_messages = {
            "name": {"required": gettext_lazy("Enter your name.")},
            "email": {"required": gettext_lazy("Enter your email address.")},
        }

    def __init__(self, *args, page, currency, link=None, **kwargs):
        """`page` is the Donate page (its suggested amounts and appeals), and `link` the query
        string of the link that brought the visitor here (?amount=&appeal=). The mixin takes
        `phone_country`.
        """
        kwargs.setdefault("label_suffix", "")  # "Your name", not "Your name:"
        super().__init__(*args, **kwargs)
        self.page = page
        self.currency = currency
        amounts = page.donation_amounts.all()
        self.suggested = {str(option.amount) for option in amounts}
        self.fields["amount"].choices = [
            (str(option.amount), AmountLabel(format_money(option.amount, currency), option.impact))
            for option in amounts
        ] + [(OTHER, AmountLabel(gettext("Other amount")))]
        self.fields["other_amount"].label = gettext("Your own amount (%(currency)s)") % {
            "currency": CURRENCIES[currency][1].strip()
        }
        # The model's choices are the admin's English; supporters read them in their language.
        self.fields["frequency"].choices = [
            (Frequency.ONE_OFF, gettext("One-off")),
            (Frequency.MONTHLY, gettext("Monthly")),
        ]

        # Appeals are chosen and linked by slug: /donate/?appeal=flood-relief.
        appeal = self.fields["appeal"]
        appeal.queryset = page.get_appeals()
        appeal.to_field_name = "slug"
        appeal.empty_label = NEEDED_MOST
        appeal.help_text = ""  # the model's note for the team, not for donors
        if self.initial.get("appeal") is None:
            self.initial["appeal"] = ""  # renders "Wherever it's needed most" as chosen

        # Not every optional field: the appeal has a default, and the mobile number's legend
        # already says it's optional.
        for name in ("message", "address", "postcode"):
            self.fields[name].show_optional = True
        if link is not None:
            self.initial.update(self.initial_from_link(link))
        if self.is_bound:
            self.instance = self.pledge_sent_before() or self.instance
        # What they'd agreed to before this copy was sent, so save() records when it changes.
        self.shown_before = self.instance.show_on_website

    def pledge_sent_before(self):
        """The pledge already saved from this copy of the form, if it's being sent again and
        nobody has started paying it: an attempt to pay is for the pledge as it was, and a paid
        pledge records money received, so neither is ever changed."""
        try:
            sent = uuid.UUID(self.data.get(self.add_prefix("submission_id"), ""))
        except ValueError:
            return None
        unpaid = Pledge.objects.filter(payments__isnull=True).exclude(
            payment_status=PaymentStatus.PAID
        )
        return unpaid.filter(submission_id=sent).first()

    def initial_from_link(self, link):
        """Preselect the amount and appeal named in the link, ignoring any that aren't offered."""
        initial = {}
        slug = link.get("appeal")
        if slug and self.fields["appeal"].queryset.filter(slug=slug).exists():
            initial["appeal"] = slug
        amount = link.get("amount", "")
        if amount in self.suggested:
            initial["amount"] = amount
        elif amount.isdecimal() and int(amount) > 0:
            initial["amount"] = OTHER
            initial["other_amount"] = int(amount)
        return initial

    def clean(self):
        cleaned_data = super().clean()
        if "amount" not in self.errors:
            other_amount = cleaned_data.get("other_amount")
            if not cleaned_data.get("amount") and other_amount:
                cleaned_data["amount"] = OTHER
            if not cleaned_data.get("amount") or (
                cleaned_data["amount"] == OTHER and not (other_amount or 0) > 0
            ):
                self.add_error("amount", CHOOSE_AN_AMOUNT)
            elif cleaned_data["amount"] != OTHER and other_amount:
                # Saving either one could record a gift the supporter didn't mean.
                self.add_error(
                    "amount", gettext("Choose a suggested amount or type your own, not both.")
                )

        # The number is only for the monthly reminder, so a one-off gift doesn't keep it.
        if cleaned_data.get("frequency") != Frequency.MONTHLY:
            cleaned_data["phone"] = ""
        self.normalise_phone_field(cleaned_data, normalise_mobile)

        return cleaned_data

    def clean_submission_id(self):
        """This copy's ID, or a new one if it's missing or unreadable (a page opened before IDs
        existed): never a reason to turn a pledge away. A new one too if this copy's pledge can't
        be changed (pledge_sent_before), so sending it again starts a new pledge."""
        sent = self.cleaned_data["submission_id"]
        if sent is None:
            return uuid.uuid4()
        sent = uuid.UUID(sent)
        if self.instance.pk is None and Pledge.objects.filter(submission_id=sent).exists():
            return uuid.uuid4()
        return sent

    def save(self, commit=True):
        pledge = super().save(commit=False)
        chosen = self.cleaned_data["amount"]
        pledge.amount = self.cleaned_data["other_amount"] if chosen == OTHER else int(chosen)
        pledge.currency = self.currency
        pledge.page = self.page
        pledge.submission_id = self.cleaned_data["submission_id"]
        if pledge.show_on_website != self.shown_before:
            pledge.show_on_website_changed_at = timezone.now()
        if commit:
            try:
                with transaction.atomic():
                    pledge.save()
            except IntegrityError:
                # The same copy sent twice at once (a double click): the first one saved it.
                return Pledge.objects.get(submission_id=pledge.submission_id)
        return pledge


class ShowGiftForm(forms.Form):
    """The thank-you and checking pages' box: the pledge form's consent to show the gift, in the
    same words, to change once they've paid (#100)."""

    show_on_website = forms.BooleanField(
        required=False, label=SHOW_GIFT_LABEL, help_text=SHOW_GIFT_HELP
    )


class QRPaidForm(forms.Form):
    """ "I've paid", the QR way's step 2: which QR code they scanned, and the transaction ID from
    their app's receipt, a screenshot of the receipt, or both. The code is picked from the ones on
    the page, so nothing else can be named. A screenshot is saved afresh here, under a name of our
    own, so an upload that isn't a picture is refused with the form's other mistakes."""

    code = forms.ChoiceField(
        label=gettext_lazy("Which app did you pay with?"),
        error_messages={"required": gettext_lazy("Choose the app you paid with.")},
    )
    transaction_id = forms.CharField(
        label=gettext_lazy("Transaction ID"), max_length=100, strip=True, required=False
    )
    receipt = forms.FileField(label=gettext_lazy("Screenshot of the receipt"), required=False)

    def __init__(self, *args, codes, **kwargs):
        super().__init__(*args, **kwargs)
        self.codes = {str(code.pk): code for code in codes}
        self.fields["code"].choices = [(pk, code.name) for pk, code in self.codes.items()]
        # With one code the page shows no choice: it's that one.
        if len(self.codes) == 1:
            self.fields["code"].initial = next(iter(self.codes))

    def clean_code(self):
        return self.codes[self.cleaned_data["code"]]

    def clean_receipt(self):
        upload = self.cleaned_data["receipt"]
        if not upload:
            return None
        extension, (saved,) = clean_image(upload, (RECEIPT_WIDTH,), RECEIPT_MAX_PIXELS)
        saved.name = f"{uuid.uuid4().hex}.{extension}"
        return saved

    def clean(self):
        cleaned = super().clean()
        sent = cleaned.get("transaction_id") or cleaned.get("receipt") or "receipt" in self.errors
        if not sent:
            self.add_error(
                "transaction_id",
                gettext_lazy("Enter the transaction ID, or add a screenshot of the receipt."),
            )
        return cleaned


class MarkPaidForm(forms.Form):
    """What the team enters when it finds a QR payment in its statement. Whole amounts only, as
    pledges are.

    Given the `payment`, it starts with today and the payment's amount, and the Reference box
    empty: the team types what its statement says, under the transaction ID the supporter gave
    ("They said: …"), so a copied ID isn't taken for a checked one (#383). Its boxes' ids end in
    the payment's, as a pledge's page can hold a form for each of its payments."""

    received_on = forms.DateField(
        label="Date received", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    # A text box with the number keypad: a number input changes when scrolled over (#97).
    amount = WholeNumberField(
        label="Amount received",
        min_value=1,
        max_value=MAX_AMOUNT,
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
    )
    reference = forms.CharField(label="Reference from the statement", max_length=100, strip=True)

    def __init__(self, *args, pledge, payment=None, **kwargs):
        if payment is not None:
            kwargs.setdefault("auto_id", f"%s-{payment.pk}")
            kwargs.setdefault(
                "initial", {"received_on": timezone.localdate(), "amount": payment.amount}
            )
        super().__init__(*args, **kwargs)
        self.pledge, self.payment = pledge, payment
        self.fields["received_on"].widget.attrs.update(
            min=timezone.localdate(pledge.created_at).isoformat(),
            max=timezone.localdate().isoformat(),
        )
        if payment is not None and payment.supporters_reference:
            # Typed on a public page, so escaped here: Django's own form templates print help
            # text with |safe.
            self.fields["reference"].help_text = format_html(
                "They said: {}", payment.supporters_reference
            )

    def clean_received_on(self):
        """Between the day the pledge was sent and today: a year typed from a Nepali statement
        (2083 for 2026) would otherwise date the gift in the future."""
        received_on = self.cleaned_data["received_on"]
        if received_on > timezone.localdate():
            raise ValidationError("It can't be after today.")
        if received_on < timezone.localdate(self.pledge.created_at):
            raise ValidationError("It can't be before the pledge was sent.")
        return received_on
