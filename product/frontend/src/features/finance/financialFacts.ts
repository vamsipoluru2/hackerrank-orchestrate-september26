export const FACTS = '/api/v1/financial-facts'
export const BASIS = 'settled_cash_excluding_unsettled_debits'
export const currencies = ['INR', 'USD', 'EUR', 'ZAR', 'IDR']
export type Profile = {
  homeCurrency: string; currentBalance: string; minimumReserve: string
  balanceAsOfDate: string | null; balanceBasis: string | null
  financialProfileConfirmed: boolean | null; expenseCoverageConfirmed: boolean | null
  expectedDebitsCompleteThrough: string | null
  weeklyEssentialAllowance?: string | null
}
export type RecordItem = {
  id: number; kind: 'INCOME' | 'EXPENSE' | 'BILL'; label: string; amount: string
  dueDate: string; status: 'UPCOMING' | 'SETTLED'; settlementDate: string | null
  currency: string | null; cashState: string | null; confirmation: string | null
  incomeKind: string | null; includedInOpeningBalance: boolean | null; balanceInclusionCurrent: boolean
}
export type Issue = { path: string; reason: string }
export type Preview = { outcome: 'ready' | 'inputs_incomplete' | 'unsupported_capability'; snapshot: unknown | null; missingInputs: Issue[] }
export type Api = <T>(path: string, init?: RequestInit, acceptedStatuses?: number[]) => Promise<T>
export class FactsError extends Error {
  constructor(public fields: Issue[]) { super('Please review the financial fields below.') }
}
export function profilePayload(form: { homeCurrency: string; currentBalance: string; minimumReserve: string; balanceAsOfDate: string; balanceBasis: string }, acknowledged: boolean) {
  if (!acknowledged || form.balanceBasis !== BASIS) throw new Error('Confirm the settled-cash balance basis before saving.')
  return { ...form, currentBalance: decimal(form.currentBalance), minimumReserve: decimal(form.minimumReserve) }
}
export function decimal(value: string, positive = false): string {
  if (!/^\d{1,17}(\.\d{1,2})?$/.test(value) || (positive && cents(value) === 0n))
    throw new Error('Enter a decimal amount with up to 17 whole digits and 2 decimal places; amounts must be positive (balance and reserve may be zero).')
  return value
}
export function cents(value: string): bigint {
  const [whole, fraction = ''] = value.split('.')
  return BigInt(whole) * 100n + BigInt(fraction.padEnd(2, '0'))
}
export function fromCents(value: bigint): string {
  return `${value / 100n}.${(value % 100n).toString().padStart(2, '0')}`
}
export function displayMoney(value: string, currency: string): string {
  // No Number conversion: grouping must not lose cents above Number.MAX_SAFE_INTEGER.
  const [whole, fraction = ''] = value.split('.')
  return `${currency} ${BigInt(whole).toLocaleString()}.${fraction.padEnd(2, '0')}`
}
export function horizonDate(date: string): string {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return ''
  const parsed = new Date(`${date}T00:00:00Z`)
  if (!Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== date) return ''
  parsed.setUTCDate(parsed.getUTCDate() + 90)
  const result = parsed.toISOString().slice(0, 10)
  return /^\d{4}-/.test(result) ? result : ''
}
export function hasEssentialCoverage(profile: Profile | null, requestDate: string): boolean {
  const horizon = horizonDate(requestDate)
  return !!(profile?.expenseCoverageConfirmed && profile.weeklyEssentialAllowance != null
    && horizon && profile.expectedDebitsCompleteThrough && profile.expectedDebitsCompleteThrough >= horizon)
}
export function coveragePayload(through: string, confirmed: boolean, allowance: string) {
  if (confirmed && !allowance) throw new Error('Enter a weekly allowance, or explicitly enter 0 if all essentials are listed.')
  return { expectedDebitsCompleteThrough: through, confirmedByUser: confirmed,
    weeklyEssentialAllowance: allowance ? decimal(allowance) : null }
}
export function coverageState(profile: Profile | null, requestDate: string): string {
  if (!profile || profile.expenseCoverageConfirmed == null) return 'Unknown — expense coverage has not been confirmed.'
  if (!profile.expenseCoverageConfirmed) return 'Needs confirmation — financial edits invalidate earlier expense coverage.'
  if (profile.weeklyEssentialAllowance == null) return 'Confirm a weekly allowance for groceries, transport and other unlisted essentials, or enter 0 if they are all listed.'
  const horizon = horizonDate(requestDate)
  if (!horizon || !profile.expectedDebitsCompleteThrough || profile.expectedDebitsCompleteThrough < horizon)
    return 'Needs reconfirmation — saved coverage does not cover this request’s full 90-day horizon.'
  return `Confirmed through ${profile.expectedDebitsCompleteThrough}. Reconfirm after financial edits.`
}
export function readinessText(preview: Preview): string {
  return preview.outcome === 'ready' && preview.snapshot != null && preview.missingInputs.length === 0
    ? 'Financial details complete' : preview.outcome === 'unsupported_capability'
      ? 'Unsupported financial details — review the fields below' : 'Financial details need attention'
}
export type RecordDraft = {
  kind: string; label: string; amount: string; dueDate: string; status: string
  flexible: boolean; protectedExpense: boolean; settlementDate: string; currency: string
  cashState: string; confirmation: string; incomeKind: string; inclusion: string
}
export function recordDraft(record?: RecordItem): RecordDraft {
  return {
    kind: record?.kind ?? 'BILL', label: record?.label ?? '', amount: record?.amount ?? '', dueDate: record?.dueDate ?? '',
    status: record?.status ?? 'UPCOMING', flexible: false, protectedExpense: false,
    settlementDate: record?.settlementDate ?? '', currency: record?.currency ?? '', cashState: record?.cashState ?? '',
    confirmation: record?.confirmation ?? '', incomeKind: record?.incomeKind ?? '',
    inclusion: record?.balanceInclusionCurrent && record.includedInOpeningBalance != null ? String(record.includedInOpeningBalance) : '',
  }
}
export function recordPayload(draft: RecordDraft) {
  if (!draft.settlementDate || !draft.currency || !draft.cashState || !draft.confirmation || !['true', 'false'].includes(draft.inclusion))
    throw new Error('Complete settlement date, currency, cash state, confirmation and opening-balance inclusion. Unknown saved values are not confirmations.')
  if ((draft.cashState === 'settled') !== (draft.inclusion === 'true'))
    throw new Error('Settled cash must already be included in the observed balance. Other cash states must not be included.')
  if (draft.kind === 'INCOME' && draft.cashState === 'scheduled' && draft.confirmation === 'confirmed' && !draft.incomeKind)
    throw new Error('Choose the type of confirmed scheduled income. Only confirmed salary can count as future income in V1.')
  return { settlementDate: draft.settlementDate, currency: draft.currency, cashState: draft.cashState,
    confirmation: draft.confirmation, incomeKind: draft.kind === 'INCOME' ? draft.incomeKind || null : null,
    includedInOpeningBalance: draft.inclusion === 'true' }
}
export function snapshotPayload(form: { itemName: string; amount: string; requestDate: string; desiredCompletionDate: string; sameDayCashFlowOrdering: string; planningGoal?: string }) {
  const horizon = horizonDate(form.requestDate)
  if (!horizon || !form.desiredCompletionDate || form.desiredCompletionDate < form.requestDate || form.desiredCompletionDate > horizon)
    throw new Error('Choose a completion deadline from the request date through 90 days afterward.')
  return { ...form, amount: decimal(form.amount, true), sameDayCashFlowOrdering: form.sameDayCashFlowOrdering || null }
}
const reasons: Record<string, string> = {
  required: 'Enter this fact; it is currently unknown.', invalid_value: 'Use a supported value, date or decimal amount (up to 2 decimal places).',
  not_confirmed: 'Review and explicitly confirm this fact.',
  must_match_request_date: 'Use the balance observation date as the request date, or save a new observed balance.',
  settled_cash_basis_must_be_confirmed: 'Confirm that this balance excludes unsettled debits in account settings.',
  does_not_cover_horizon: 'Confirm all essential and expected expenses through the request date plus 90 days.',
  confirm_allowance_or_explicit_zero: 'Enter a weekly allowance for unlisted essentials, or explicitly enter 0 if all are listed.',
  confirm_for_current_balance_observation: 'Review opening-balance inclusion for this record against the latest saved balance.',
  cash_meaning_not_confirmed: 'Clarify whether this cash flow is confirmed or unconfirmed.',
  debit_obligation_must_be_confirmed: 'Review and confirm this outstanding expense obligation.',
  future_income_type_required: 'Choose the income type. Only confirmed salary is supported as future income.',
  required_for_confirmed_scheduled_credit: 'Choose the type of confirmed scheduled income.',
  fx_not_supported: 'V1 has no currency conversion. Reconcile this record with your home-currency ledger; do not merely relabel a foreign amount.',
  settled_history_must_be_in_observed_balance: 'Settled activity must be included in a balance observed on or after its settlement date.',
  contradicts_settled_cash_basis: 'Choose included for settled cash; choose not included for other cash states.',
  contradicts_declared_balance_basis: 'Unsettled activity must not already be included in this settled-cash balance.',
  confirm_profile_before_balance_inclusion: 'Save an observed balance and its basis before confirming record inclusion.',
  settled_after_balance_observation: 'Correct the settlement date or save a balance observed on or after settlement.',
  must_be_within_forecast: 'Choose a deadline from the request date through 90 days afterward.',
  forecast_date_out_of_range: 'Use a date with room for a full 90-day horizon within years 1–9999.',
  only_applicable_to_income: 'Income type applies only to income records.',
  too_many_relevant_records: 'This ledger exceeds the 1,000-record preview limit and needs reconciliation.',
  invalid_json_or_field_type: 'Review dates and decimal amounts. Money must be sent as decimal text.',
}
export function issueText(issue: Issue): string {
  return `${issue.path}: ${reasons[issue.reason] ?? 'Review this financial field and save a supported value.'}`
}
