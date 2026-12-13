# Extending the site

The bigger changes that come up most: a new page type, a new snippet or setting, a new content
block, and a new payment provider. Each is done test-first ([Testing](testing.md)) and in the app it belongs to
([the dependency rule](../site/overview.md#apps-and-what-they-own)).

## Add a page type

A new kind of page, such as an events listing. Copy the shape of an existing one:
`home.StandardPage` is the simplest, `campaigns.CampaignPage` the fullest.

1. **Choose the app.** The feature's own app, or a new one; never `core`, which has no page types.
   A new app goes in `INSTALLED_APPS` and in production's loggers
   ([Overview](../site/overview.md#logging)), and gets a `tests/` package.
2. **Write the tests first:** a factory based on `wagtail_factories.PageFactory`; the page renders
   under its allowed parent (`home_page` fixture); it can't be created anywhere else; editing it
   through the real admin as the `editor` fixture, with Wagtail's form-data helpers (as in
   `campaigns/tests/test_campaigns.py`); and for a listing, that private pages stay out and the
   query count doesn't grow per item (`cold_cache_queries`).
3. **Write the model.** Put `PublishGuardMixin` (`core/publishing.py`) first among its bases, so
   the page can't go live with placeholder text or before the privacy notice
   (`test_every_page_type_is_guarded` fails without it). Mix in `SocialMetaMixin` (sharing image
   on the Promote tab, falling back to a `hero_image` field); give it `body = StreamField(BaseStreamBlock(), blank=True)` so editors get
   the same blocks as everywhere; images are a nullable `ForeignKey` to `core.CustomImage` with
   `on_delete=SET_NULL`; add `search_fields` (and `api_fields` if it belongs in the API); set
   `parent_page_types` and `subpage_types` so it only goes where it makes sense. Then
   `makemigrations`.
4. **Any listing of it filters `.live().public()`** and, for visitors, by language (`locale_id`),
   unless it's `child_of(self)` ([Security](security.md), [Languages](../site/languages.md#keeping-each-language-to-itself)).
   Cards with photos wrap the queryset in `with_card_images()`
   ([Images](../site/images.md#card-listings)).
5. **Write the template** in `<app>/templates/<app>/<model_name>.html`, extending `base.html` and
   rendering the body with `{% include "includes/streamfield.html" with stream=page.body %}`.
   Style it mobile first (load the `mobile-first` skill). Mark every word the template shows for
   translation and add the Nepali ([Menus, buttons and messages](../site/languages.md#menus-buttons-and-messages));
   a test fails on unmarked text.
6. **Measure it:** add the page to `BUDGETS` in `charity/tests/test_query_budgets.py` at the count
   it runs now, add an example to `seed_demo` if the demo should have one, and add its address to
   `PATHS` in `charity/tests/test_demo_layout_browser.py` so CI checks it at six widths.
7. **Document it** in the [page tree](../site/overview.md#the-page-tree) and the page of
   [The site](../site/index.md) it belongs to.

## Add a snippet or setting

A **snippet** is reusable content that isn't a page (like partners or testimonials); a
**setting** is site-wide configuration (like Site settings or the banner). Both need one step
that's easy to miss: **a data migration that gives the Editors and Moderators groups their
permissions**, or editors can't see the new item in the admin.

1. **Write the tests first:** the model and how it renders, and what editors and moderators can
   do with it, logged in as the `editor` and `moderator` fixtures, never as a superuser (follow
   `core/tests/test_permissions.py`). The permission tests fail until the migration exists.
2. **Write the model and register it.** A snippet is registered with a `SnippetViewSet` in the
   app's `wagtail_hooks.py`; add `DraftStateMixin`, `RevisionMixin`, `LockableMixin` and
   `PreviewableMixin` (as testimonials have) when the content needs sign-off before going live. A
   snippet that readers see needs `TranslatableMixin`, and templates list it with
   `in_reading_language` ([Languages](../site/languages.md#snippets-and-settings-text)). A setting
   subclasses `BaseSiteSetting` (one per site) with `@register_setting`, and templates read it as
   `settings.<app>.<ModelName>`; text it shows readers goes in a `TextInEachLanguage` row model, as
   the banner's message does. Text that must say the same to every reader (an address, a refund
   policy) is listed in the row model's `in_every_language`, text every language must have even
   when none does (the registration line) in its `required_in_every_language`, and the setting uses
   `base_form_class = TextInEachLanguageForm`. Shared ones go in `core`, feature ones in their app. Then
   `makemigrations`.
3. **Grant the permissions in a data migration**, modelled on
   `core/migrations/0004_editor_and_moderator_permissions.py`. What matters:
   - it must **`get_or_create`** the permission rows, because on a new database Django and Wagtail
     create them only after every migration has run;
   - it depends on `wagtailcore.0002_initial_data`, which creates the groups, and skips a group
     that doesn't exist;
   - a setting needs only `change`; a snippet with drafts also has `publish`, `lock` and `unlock`,
     which go to moderators only if editors should draft and moderators publish.

   Decide what each group may do from the table in
   [Editors and permissions](../site/editors-and-permissions.md), and add the new row there.
   Why it's a migration: [Decisions](../decisions.md#group-permissions-granted-in-data-migrations).
4. **Document it** on the page of [The site](../site/index.md) it belongs to.

A number field on any model (an `IntegerField` or `DecimalField`, or a subclass) is a text box
with a number keypad in every admin form built from panels, never `<input type="number">`, which a
scroll over it changes; it accepts "1,00,000" too (`core/number_fields.py`, #97). A
`ModelViewSet` with `form_fields` instead of panels gets it by returning `number_formfield()` from
its `formfield_for_dbfield`, as `PledgeViewSet` does; a form written by hand uses
`WholeNumberField` or `DecimalNumberField`, and a form page's Number question is a
`DecimalNumberField` (`CopyIdFormBuilder`, #311). A panel's own widget still wins, as the logo size
slider's does.

## Add a content block

Every page body uses `BaseStreamBlock` (`core/blocks.py`), so a block added there is offered on
every page type at once.

1. **Write the tests first** in `core/tests/test_blocks.py`: the block renders what it should (its
   `render()` with raw data), any validation, and add it to
   `test_base_stream_block_offers_every_content_block`, which lists every block by name.
2. **Write the block** as a `StructBlock` with an icon and a template in
   `core/templates/core/blocks/`, and add it to `BaseStreamBlock` where it should appear in the
   editor's menu. Rich text uses `RICH_TEXT_FEATURES`. Validation goes in `clean()`, raising
   `StructBlockValidationError` with per-field errors so the editor sees which field is wrong (as
   the call-to-action block does). Extra template context goes in `get_context()`; a block that
   picks a snippet subclasses `SnippetChooserBlock`. A change to `BaseStreamBlock` changes every
   page's body, so `makemigrations` writes one migration per app with a StreamField.
3. **Keep it fast and safe:** a block that queries the database runs that query on every page
   it's on, so use `select_related` and check the [query budgets](performance.md); a block that
   lists pages filters `.live().public()` and by language. Images use `{% picture %}` with `sizes`
   matching the layout ([Images](../site/images.md)), and the template is styled mobile first.
4. **Document it** in the block table in [Pages and content](../site/pages-and-content.md#content-blocks).

## Add a payment provider

A new way to pay online, such as IME Pay, Fonepay or connectIPS. Providers live in
`nepal_payments/`, a package that imports nothing from Django or this site, so it can be published
for any Python project (#196); `nepal_payments/README.md` has the whole contract. Adding one is a
file:

1. **Create `nepal_payments/providers/<code>.py`** with one `PaymentProvider` subclass: its `code`
   (permanent, lowercase letters and digits), `name`, `currencies`, `min_amount`, `keys`,
   `order` and `statuses` (every word its check answers with, what it means and a sentence for
   the team, such as "The payer cancelled at IME Pay. Nothing was taken."), `needs_checking` (its
   words that mean a person must look, such as a partial refund), `logo` (its own logo file,
   unchanged, put in `nepal_payments/static/payment-logos/`; its pay button shows it, and the
   contract test fails a provider without one), `test_keys` and `test_login` if the provider
   publishes a test system, and `opens_once` if its payment page takes the payer only once; then
   `start()` (where
   to send the payer) and `check()` (ask the provider what became of a payment, with its word).
   Reach the provider only through `nepal_payments.http.request_json`.
2. **Run the tests.** `nepal_payments/tests/test_contract.py` checks every provider it finds,
   yours included. Then write `nepal_payments/tests/test_<code>.py` for the provider's own API,
   with the `provider_server` fixture answering in its place.
3. **List its keys** in [Running the live site](../hosting.md#paying-pledges-online), and add a
   row to the README's table of providers and to its logo table, the test account to
   [Paying a pledge](../site/appeals-and-giving.md#paying-a-pledge), and a changelog entry.

Nothing else changes: the pay page, the admin and the settings work from the registry, and a
payment's `method` choices are a function, so there's no migration. A charity turns the provider
on by setting its `DJANGO_PAYMENT_<CODE>_<KEY>` variables.
