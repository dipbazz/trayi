"""Going back to the version before #305: an appeal without a target gets 0, which that version can
show, instead of the empty target that stops its page.

Migrations change tables, which SQLite can't do inside the transaction a normal test runs in, so
this test commits to the database, which is emptied after it.
"""

from decimal import Decimal

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from wagtail.models import Locale, Page

from campaigns.models import CampaignPage

BEFORE = [("campaigns", "0018_qr_image_read_only_by_clean_image")]


@pytest.fixture
def root():
    """The page tree's root, which an earlier test of this kind may have removed."""
    Locale.objects.get_or_create(language_code="en")
    return Page.get_first_root_node() or Page.add_root(instance=Page(title="Root"))


@pytest.fixture
def migrated_back():
    """Migrates the database back to before #305, giving the models as they were then; migrated
    forward again when the test ends."""

    def back():
        executor = MigrationExecutor(connection)
        executor.migrate(BEFORE)
        executor.loader.build_graph()
        return executor.loader.project_state(BEFORE).apps

    yield back
    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())


@pytest.mark.django_db(transaction=True)
def test_going_back_gives_an_appeal_without_a_target_0(root, migrated_back):
    for slug, target in (("everyday-care", None), ("clean-water", Decimal("5000"))):
        root.add_child(
            instance=CampaignPage(title=slug, slug=slug, summary="Help.", target_amount=target)
        )

    appeals = migrated_back().get_model("campaigns", "CampaignPage").objects

    assert dict(appeals.values_list("slug", "target_amount")) == {
        "everyday-care": Decimal("0"),
        "clean-water": Decimal("5000"),
    }
