"""Verify time, prerequisite, budget and surveyed-area constraints in grant sequencing."""
from service.domain import grant_scheduler
from service.domain.availability import Window
from tests.test_domain_workflow import Workbench


class GrantSchedulerTests(Workbench):
    def setUp(self):
        super().setUp()
        self.slots = [grant_scheduler.normalize(row) for row in self.feed["records"][:4]]
        self.raw_query = {key: self.request[key] for key in grant_scheduler.REQUIRED}
        self.query = grant_scheduler.query(self.raw_query)
        self.span = Window(self.request["start_at"], self.request["end_at"])

    def test_early_verification_cannot_follow_work(self):
        option = grant_scheduler.rank(self.slots, self.query, self.span, self.at)[0]
        self.assertEqual(option["resources"], ["survey-10", "fabric-16", "verify-19"])
        self.assertEqual(option["evidence"]["cost"], 1300)
        self.assertEqual(option["evidence"]["remaining_budget"], 200)

    def test_whole_path_budget_not_individual_slot_cost_controls_eligibility(self):
        too_low = self.query | {"budget": 1299}
        exact = self.query | {"budget": 1300}
        self.assertFalse(grant_scheduler.ranked_sequences(self.slots, too_low))
        self.assertEqual(len(grant_scheduler.ranked_sequences(self.slots, exact)), 1)

    def test_area_requirement_propagates_from_first_slot(self):
        survey, fabric, verify, early = self.slots
        undersize = fabric | {"metered_area": survey["metered_area"] - 1}
        self.assertFalse(grant_scheduler.ranked_sequences([survey, undersize, verify, early], self.query))

    def test_only_a_signed_prefix_can_skip_work(self):
        with self.assertRaisesRegex(ValueError, "initial prefix"):
            grant_scheduler.query(self.raw_query | {"already_signed": ["fabric"]})
        after = grant_scheduler.query(self.raw_query | {"already_signed": ["survey", "fabric"]})
        self.assertEqual(after["remaining"], ["verify"])

    def test_window_and_crew_qualification_are_hard_gates(self):
        fabric = self.slots[1]
        closer = self.query | {"grant_deadline": fabric["end_at"] - 1}
        self.assertEqual(grant_scheduler.exclude(fabric, closer, self.span, self.at), "grant_or_request_window")
        self.assertEqual(grant_scheduler.exclude(fabric | {"qualification": 2}, self.query, self.span, self.at),
                         "qualification_missing")

    def test_earliest_feasible_schedule_wins_and_ties_prefer_cost(self):
        survey, fabric, verify, early = self.slots
        cheap_late = verify | {"id": "verify-later", "cost": 80, "end_at": verify["end_at"] + 600}
        cheap_same_end = verify | {"id": "verify-other", "cost": 90}
        plans = grant_scheduler.ranked_sequences([survey, fabric, verify, early, cheap_late, cheap_same_end], self.query)
        self.assertEqual([path[-1]["id"] for path in plans], ["verify-other", "verify-19", "verify-later"])
