/**
 * "Did any of these happen?" has more than forty answers. What many people have stands open; the rest is in groups that
 * the page folds. Every item is in exactly one place, which a test compares with the server's list.
 */
const GROUPS = {
  common: [
    "self_employment", "interest_or_dividends", "investment_sales", "digital_assets", "unemployment", "state_tax_refund",
    "taxable_scholarship", "foreign_income", "overtime_pay", "tip_income", "student_loan_interest", "ira_contribution",
    "roth_ira_contribution",
    "hsa_contribution", "education_costs",
  ],
  work: [
    "household_work_without_w2", "unreported_tips", "inmate_wages", "clergy_or_church_wages", "medicaid_waiver_payments",
    "educator_expenses", "military_or_performer_expenses", "incentive_stock_options",
  ],
  property: ["property_sale", "rental_or_royalty", "partnership_estate_or_trust", "capital_loss_carryover"],
  retirement: [
    "social_security", "retirement_distribution", "disability_pension", "retirement_savings_distribution",
    "early_retirement_withdrawal",
  ],
  other_money: ["gambling_or_prizes", "alimony", "cancelled_debt", "gift_from_abroad", "registered_partner", "other_income"],
  home: [
    "car_loan_interest", "casualty_or_disaster_loss", "adoption", "home_energy", "clean_vehicle", "household_employee",
    "first_home_credit_repayment",
  ],
  taxes: ["foreign_tax_paid", "prior_year_amt_credit", "other_credit_or_tax"],
} as const;
export type ItemGroup = keyof typeof GROUPS;
export const ITEM_GROUPS: Record<ItemGroup, readonly string[]> = GROUPS;

/** The options in their groups, each group in the server's order. An item without a group yet is not hidden in one. */
export function groupItems(options: string[]): { common: string[]; less: { group: Exclude<ItemGroup, "common">; items: string[] }[] } {
  const { common: _, ...less } = ITEM_GROUPS;
  const folded = Object.entries(less).map(([group, names]) => ({
    group: group as Exclude<ItemGroup, "common">,
    items: options.filter((option) => names.includes(option)),
  }));
  return {
    common: options.filter((option) => !folded.some(({ items }) => items.includes(option))),
    less: folded.filter(({ items }) => items.length > 0),
  };
}
