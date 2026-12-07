"""Bind catalog publication, live recommendations and downstream decisions."""
from . import availability, catalog, commitments, shortlist
from . import grant_scheduler as rules


def configure(db):
    catalog.configure(db)
    availability.configure(db)
    shortlist.configure(db)
    commitments.configure(db)


def stage(db, data):
    return catalog.stage(db, data, rules.normalize)


def recommend(db, data):
    return shortlist.assemble(db, data, rules, commitments.occupied)


def issue(db, data):
    return commitments.issue(db, data, rules)


ACTIONS = {
    "stage-retrofit-crews": stage,
    "publish-retrofit-capacity": catalog.activate,
    "catalog-history": catalog.overview,
    "post-crew-slot-hold": availability.post,
    "notice-history": availability.history,
    "inspect-availability": availability.impact,
    "recommend-retrofit-phases": recommend,
    "inspect-offer": shortlist.inspect,
    "list-recent-offers": shortlist.recent,
    "reserve-retrofit-sequence": issue,
    "inspect-retrofit-reservation": commitments.inspect,
    "withdraw-retrofit-reservation": commitments.withdraw,
    "list-occupied-resources": commitments.schedule,
    **rules.ACTIONS,
}
# Mutable recommendations and live decisions always recheck upstream state.
REPLAY_ACTIONS = set()
