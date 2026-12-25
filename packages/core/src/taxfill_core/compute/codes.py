"""Every code the calculator can say. Each needs a text; docs/dev/WEB_CONTRACT.md gives their params.

A code that is not in these lists fails test_compute_codes.py, and so does a listed code nothing says."""
__all__ = ["NOTE_CODES", "PROBLEM_CODES"]

PROBLEM_CODES = frozenset({
    "age_65_not_covered", "alternative_minimum_tax_not_covered", "answer_not_covered", "answer_not_readable",
    "box_14_not_covered", "box_not_covered", "box_not_readable", "care_benefits_on_separate_return_not_covered",
    "care_benefits_over_limit_not_covered", "care_for_unlisted_person_not_covered", "charity_limit_not_covered",
    "child_elsewhere_not_covered", "child_unearned_income_tax_not_covered", "claimed_as_dependent_not_covered",
    "community_property_not_covered", "credit_after_disallowance_not_covered", "dependent_cannot_be_claimed",
    "dependents_not_covered", "dependents_of_a_dependent_not_covered", "dividend_adjustments_not_covered",
    "dividend_source_not_covered", "document_box_missing", "document_kind_not_covered", "document_missing",
    "document_not_entered", "document_owner_not_covered", "dual_status_not_covered",
    "eic_after_disallowance_not_covered", "excess_deferral_possible", "excess_social_security_not_covered",
    "facts_contradict", "filing_status_not_covered", "first_year_choice_made", "first_year_choice_not_available",
    "foreign_account_income_not_covered", "foreign_tax_credit_not_covered", "foreign_trust_not_covered",
    "gifts_of_property_not_covered", "gifts_over_limit_not_covered", "income_code_not_covered",
    "interest_adjustments_not_covered", "interest_not_covered", "internal_check_failed",
    "investment_income_not_covered", "item_not_covered", "itemized_deductions_not_covered",
    "itemizing_may_be_larger", "left_before_year_end", "mortgage_interest_limit_not_covered", "negative_amount",
    "no_investment_income", "nondividend_over_basis_not_covered", "other_itemized_not_covered", "pay_without_w2_not_covered",
    "possible_duplicate_document", "question_open", "question_unknown", "residency_not_covered",
    "residency_not_settled", "royalty_not_covered", "sale_in_another_year", "sales_adjustments_not_covered",
    "sales_not_covered", "same_document_entered_twice", "savers_credit_may_be_due", "schedule_b_not_covered",
    "section_6013_election_not_covered", "separated_spouse_care_not_covered", "spouse_not_resident_all_year",
    "state_tax_limit_not_covered", "student_or_disabled_spouse_not_covered", "tips_beyond_box_7_not_covered",
    "tips_over_wage_base_not_covered", "too_many_payers_not_covered", "too_many_sales", "treaty_amount_over_limit",
    "treaty_claim_not_covered", "treaty_exempt_pay_not_settled", "treaty_gain_exemption_not_covered", "treaty_rate_not_covered",
    "treaty_status_changed", "treaty_time_limit_over", "unlisted_child_not_covered", "w2_code_not_covered",
    "year_not_covered", "year_not_over",
})

NOTE_CODES = frozenset({
    "capital_loss_left_for_next_year", "care_provider_needed", "care_statement_needed",
    "child_credit_income_too_high", "closer_connection_not_considered", "deductions_not_allowed_for_nonresident",
    "dependents_not_allowed_for_nonresident", "dependents_statement_needed", "dual_status_paper_only",
    "dual_status_statement_withholding", "education_credit_not_open", "education_credits_income_too_high",
    "education_credits_not_for_a_dependent", "education_credits_not_on_separate_return", "fbar_due", "fbar_not_decided",
    "first_year_choice_available", "first_year_choice_closed", "first_year_choice_statement_needed", "flat_local_tax_not_deducted",
    "foreign_tax_credit_not_claimed", "foreign_tax_over_the_tax_is_lost", "form_8843_goes_with_it", "form_8938_not_checked",
    "gains_not_from_us_sources", "gains_not_taxed_under_183_days", "interest_not_taxed",
    "itemized_larger_than_standard", "new_york_insurance_not_deducted", "niit_state_tax_not_deducted", "no_net_gain",
    "one_employer_withheld_too_much_social_security", "payer_form_depends_on_status", "payer_form_fits_now",
    "payer_treated_as_us_person", "sales_tax_not_considered",
    "schedule_eic_needed", "schedule_oi_open", "scholarship_above_tuition", "scholarship_more_than_tuition", "school_details_needed",
    "social_security_withheld_while_exempt", "spouse_must_itemize_too", "state_tax_on_exempt_wages_left_out",
    "student_loan_interest_not_allowed", "student_loan_interest_not_for_a_dependent",
    "student_loan_interest_not_on_separate_return", "tips_and_overtime_not_on_separate_return",
    "treaty_exemption_not_claimed", "treaty_green_card_not_checked", "treaty_not_checked", "treaty_not_claimed", "treaty_rates_not_claimed",
    "treaty_statement_for_w2_wages", "treaty_student_work_is_your_position", "treaty_teacher_not_checked",
    "underpayment_penalty_not_figured",
    "vehicle_number_needed", "voluntary_plan_not_deducted", "wa_cares_not_deducted",
})
