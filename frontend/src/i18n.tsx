import { createContext, useContext } from "react";
import type { Issue } from "./api";

export type Lang = "bn" | "en";

const en = {
  lang: "en" as Lang,
  appName: "MIS Portal",
  signIn: "Sign in", email: "Email", password: "Password", code: "6-digit code from your authenticator app",
  signOut: "Sign out", language: "বাংলা",
  mfaTitle: "Turn on two-step sign-in",
  mfaHelp: "Your role needs a second step at sign-in. In Google Authenticator or Microsoft Authenticator, choose “Enter a setup key” and type this key:",
  mfaConfirm: "Confirm",
  tabBoard: "Status board", tabUpload: "Upload file",
  reportType: "Report", date: "Date", branch: "Branch", file: "File (.xlsx, .xls, .csv, up to 10 MB)",
  upload: "Upload", uploading: "Uploading…",
  receivedOnTime: "Received on time. Thank you!", receivedLate: "Received, but after the cut-off time.",
  cutoff: "Cut-off", todaysFiles: "Files received for this date", noFiles: "No files yet.",
  yourStatus: "Your branch today",
  submitted: "submitted", refresh: "Refresh", download: "Download",
  colBranch: "Branch", colStatus: "Status", colFirst: "First received", colLast: "Latest", colVersions: "Versions",
  on_time: "On time", late: "Late", missing: "Missing", pending: "Not yet due",
  noReportTypes: "No report types set up yet. Ask your MIS administrator.",
  loading: "Loading…", via: "via",
  rejected: "Fix and resubmit",
  p_accepted: "Checked", p_rejected: "Has errors", p_needs_mapping: "Format not set up", p_unprocessed: "Not checked",
  resAccepted: "Received and checked. Thank you!", resNeedsMapping: "Received. The MIS team will set up this file format.",
  resRejected: "The file has errors. Please fix these rows and upload again:",
  colCheck: "Check", setUpMapping: "Set up format", back: "Back",
  mapTitle: "File format for", sheet: "Sheet", headerRow: "Header row", field: "Field", sourceColumn: "Column in the file",
  notInFile: "— not in file —", saveMapping: "Save and check files", required: "required",
  mapSaved: "Saved as version", reprocessed: "files checked", previewOf: "First rows of the file",
  row: "Row", i_required: "is empty", i_not_number: "is not a number", i_not_integer: "is not a whole number",
  i_not_date: "is not a date (use DD/MM/YYYY)", i_not_text: "is not text", i_below_min: "is below {limit}",
  i_above_max: "is above {limit}", i_duplicate: "is repeated (first on row {first_row})",
  i_column_missing: "column not found", i_header_row_missing: "header row not found",
  i_no_rows: "the file has no data rows", i_unreadable: "the file could not be read",
  i_total_row_skipped: "total row skipped",
  i_unknown_code: "is not in the {master} list", i_product_mismatch: "does not match {factors} = {expected}",
  i_lookup_empty: "{master} list is empty, not checked", i_not_month: "is not a month (use 2027-01)",
  seeErrors: "See errors",
  whoSends: "Who sends this report", allBranches: "All branches",
  tabRecon: "Reconciliation", reconciliation: "Reconciliation", runRecon: "Run reconciliation",
  reconRan: "Reconciliation run. Explain every exception, then submit for sign-off.",
  reconHelp: "Matches each branch's totals from two sources. Nothing is changed in either source.",
  newRecon: "New reconciliation", leftSide: "First source", rightSide: "Second source", amountField: "Amount field",
  branchFrom: "Branch comes from", submittingBranch: "The branch that sent the file", fieldInFile: "Field in the file",
  tolAbs: "Tolerance (Tk)", tolPct: "Tolerance (%)", tolerance: "Tolerance", noReconRuns: "Not run for this date yet.",
  recon_open: "Open", recon_submitted: "Waiting for sign-off", recon_signed_off: "Signed off", recon_superseded: "Replaced",
  submittedBy: "submitted by", signedBy: "signed off by", netDiff: "Net difference", exceptionsCount: "Exceptions",
  result: "Result", difference: "Difference", sourceRows: "Source rows", explanation: "Explanation",
  kind_exact: "Matched", kind_tolerance: "Within tolerance", kind_group: "Matched (several)", kind_difference: "Difference",
  kind_left_only: "Only in first", kind_right_only: "Only in second",
  submitForSignOff: "Submit for sign-off", reconSubmitted: "Submitted for sign-off.", signOff: "Sign off",
  reconSigned: "Signed off.", returnReason: "Reason (needed to return)", returnIt: "Return", reconReturned: "Returned.",
  notOwnRecon: "You prepared this reconciliation, so someone else must sign it off.",
  layout: "Report layout", tpl_sales_flash: "Sales flash", tpl_stock_position: "Stock position",
  stockValue: "Stock value", low: "Low", outOfStock: "Out of stock", negativeStock: "Negative (check data)",
  notInList: "Not in SKU list", valueChange: "Value change", stockAlerts: "Stock alerts", closingQty: "Closing qty",
  reorderLevel: "Reorder level", alert_negative: "Negative", alert_zero: "Out of stock", alert_low: "Low",
  tabSetup: "Setup", branches: "Branches", emailIn: "Email-in address", edit: "Edit", addBranch: "Add branch",
  saved: "Saved.", users: "Users", active: "active", role: "Role", twoStep: "Two-step", access: "Access", you: "you",
  on: "On", off: "Off", deactivate: "Deactivate", activate: "Activate", resetPassword: "New password",
  resetTwoStep: "Reset two-step", mfaReset: "Two-step sign-in reset; the user sets it up again at next sign-in.",
  passwordOnce: "Give this password to the user now; it is not shown again:", tempPassword: "Temporary password",
  generatePw: "Generate", addUser: "Add user",
  role_admin: "Admin", role_mis_officer: "MIS officer", role_approver: "Approver", role_submitter: "Branch submitter",
  role_viewer: "Viewer",
  reportTypes: "Report types", fieldName: "Field", label: "Column label", type: "Type", onError: "If wrong",
  skuList: "Must be in SKU list", key: "Unique key", remove: "Remove", addField: "Add field",
  type_text: "Text", type_number: "Number", type_integer: "Whole number", type_date: "Date",
  sevBlock: "Reject file", sevWarn: "Warn only",
  ruleTitle: "Cross-check", ruleOn: "Check that", factor: "Value", newReportType: "New report type", create: "Create",
  fieldsHelp: "Changes apply to files received from now on; files already received keep their earlier check.",
  tabReports: "Reports", generate: "Generate report", generated: "Report generated. It now waits for approval.",
  reportHelp: "Generated reports must be approved by a second person before they can be sent.",
  noRuns: "No report generated for this date yet.", version: "Version",
  run_pending_approval: "Waiting for approval", run_approved: "Approved", run_rejected: "Rejected",
  run_superseded: "Replaced", run_distributed: "Sent",
  show: "Show figures", hide: "Hide figures", generatedBy: "Made by", decidedBy: "decided by", sentTo: "sent to",
  branchesReported: "branches reported", todayTotal: "Today", achievement: "Achievement", days: "Days",
  mtdTarget: "MTD target", notAccepted: "Not accepted", downloadExcel: "Download Excel", downloadPdf: "Download PDF", note: "Note (needed to reject)",
  approve: "Approve", reject: "Reject", approvedMsg: "Approved.", rejectedMsg: "Rejected.",
  notOwn: "You made this report, so someone else must approve it.", send: "Send to recipients",
  sentMsg: "Sent.", recipients: "Recipients (one email per line)", save: "Save", recipientsSaved: "Recipients saved.",
  tabMasters: "Master data", skuTitle: "Products (SKUs)", targetTitle: "Monthly targets",
  skuHelp: "Upload the full product list. Codes are matched without regard to case; nothing is deleted.",
  targetHelp: "One row per branch and month. Uploading again replaces that month's target.",
  template: "Download template", masterSaved: "Saved", added: "added", updated: "updated",
  masterNotSaved: "Nothing was saved. Fix these rows and upload again:",
  search: "Search", skuCode: "Code", name: "Name", category: "Category", unitPrice: "Unit price",
  month: "Month", targetAmount: "Target", noTarget: "No target",
};

const bn: typeof en = {
  lang: "bn",
  appName: "MIS পোর্টাল",
  signIn: "সাইন ইন", email: "ইমেইল", password: "পাসওয়ার্ড", code: "Authenticator অ্যাপের ৬ অঙ্কের কোড",
  signOut: "সাইন আউট", language: "English",
  mfaTitle: "দুই ধাপের সাইন-ইন চালু করুন",
  mfaHelp: "আপনার ভূমিকার জন্য সাইন-ইনে দ্বিতীয় ধাপ লাগবে। Google Authenticator বা Microsoft Authenticator-এ “Enter a setup key” বেছে এই কী লিখুন:",
  mfaConfirm: "নিশ্চিত করুন",
  tabBoard: "স্ট্যাটাস বোর্ড", tabUpload: "ফাইল আপলোড",
  reportType: "রিপোর্ট", date: "তারিখ", branch: "শাখা", file: "ফাইল (.xlsx, .xls, .csv, সর্বোচ্চ ১০ MB)",
  upload: "আপলোড করুন", uploading: "আপলোড হচ্ছে…",
  receivedOnTime: "সময়মতো জমা হয়েছে। ধন্যবাদ!", receivedLate: "জমা হয়েছে, তবে শেষ সময়ের পরে।",
  cutoff: "শেষ সময়", todaysFiles: "এই তারিখে জমা হওয়া ফাইল", noFiles: "এখনো কোনো ফাইল নেই।",
  yourStatus: "আজ আপনার শাখা",
  submitted: "জমা হয়েছে", refresh: "রিফ্রেশ", download: "ডাউনলোড",
  colBranch: "শাখা", colStatus: "অবস্থা", colFirst: "প্রথম জমা", colLast: "সর্বশেষ", colVersions: "সংস্করণ",
  on_time: "সময়মতো", late: "দেরিতে", missing: "জমা হয়নি", pending: "সময় বাকি",
  noReportTypes: "কোনো রিপোর্টের ধরন এখনো সেট করা হয়নি। MIS অ্যাডমিনকে জানান।",
  loading: "লোড হচ্ছে…", via: "মাধ্যম",
  rejected: "ঠিক করে আবার দিন",
  p_accepted: "যাচাই হয়েছে", p_rejected: "ভুল আছে", p_needs_mapping: "ফরম্যাট সেট হয়নি", p_unprocessed: "যাচাই হয়নি",
  resAccepted: "জমা ও যাচাই হয়েছে। ধন্যবাদ!", resNeedsMapping: "জমা হয়েছে। MIS টিম এই ফাইলের ফরম্যাট সেট করবে।",
  resRejected: "ফাইলে ভুল আছে। নিচের সারিগুলো ঠিক করে আবার আপলোড করুন:",
  colCheck: "যাচাই", setUpMapping: "ফরম্যাট সেট করুন", back: "ফিরে যান",
  mapTitle: "ফাইলের ফরম্যাট:", sheet: "শিট", headerRow: "হেডার সারি", field: "ঘর", sourceColumn: "ফাইলের কলাম",
  notInFile: "— ফাইলে নেই —", saveMapping: "সেভ করে ফাইল যাচাই করুন", required: "আবশ্যক",
  mapSaved: "সেভ হয়েছে — সংস্করণ", reprocessed: "টি ফাইল যাচাই হয়েছে", previewOf: "ফাইলের প্রথম সারিগুলো",
  row: "সারি", i_required: "খালি", i_not_number: "সংখ্যা নয়", i_not_integer: "পূর্ণসংখ্যা নয়",
  i_not_date: "তারিখ নয় (DD/MM/YYYY লিখুন)", i_not_text: "লেখা নয়", i_below_min: "{limit}-এর কম",
  i_above_max: "{limit}-এর বেশি", i_duplicate: "একাধিকবার আছে (প্রথম সারি {first_row})",
  i_column_missing: "কলাম পাওয়া যায়নি", i_header_row_missing: "হেডার সারি পাওয়া যায়নি",
  i_no_rows: "ফাইলে কোনো ডেটা সারি নেই", i_unreadable: "ফাইলটি পড়া যায়নি",
  i_total_row_skipped: "মোট-এর সারি বাদ দেওয়া হয়েছে",
  i_unknown_code: "{master} তালিকায় নেই", i_product_mismatch: "{factors} = {expected}-এর সাথে মেলে না",
  i_lookup_empty: "{master} তালিকা খালি, যাচাই হয়নি", i_not_month: "মাস নয় (2027-01 লিখুন)",
  seeErrors: "ভুলগুলো দেখুন",
  whoSends: "কারা এই রিপোর্ট পাঠায়", allBranches: "সব শাখা",
  tabRecon: "মিলকরণ", reconciliation: "মিলকরণ", runRecon: "মিলকরণ চালান",
  reconRan: "মিলকরণ হয়েছে। প্রতিটি ব্যতিক্রমের ব্যাখ্যা লিখে অনুমোদনের জন্য জমা দিন।",
  reconHelp: "দুটি উৎসের প্রতিটি শাখার মোট মিলিয়ে দেখা হয়। কোনো উৎসে কিছু বদলানো হয় না।",
  newRecon: "নতুন মিলকরণ", leftSide: "প্রথম উৎস", rightSide: "দ্বিতীয় উৎস", amountField: "টাকার ঘর",
  branchFrom: "শাখা কোথা থেকে", submittingBranch: "যে শাখা ফাইল পাঠিয়েছে", fieldInFile: "ফাইলের ঘর",
  tolAbs: "ছাড় (টাকা)", tolPct: "ছাড় (%)", tolerance: "ছাড়", noReconRuns: "এই তারিখে এখনো চালানো হয়নি।",
  recon_open: "খোলা", recon_submitted: "অনুমোদনের অপেক্ষায়", recon_signed_off: "অনুমোদিত", recon_superseded: "বদলানো",
  submittedBy: "জমা দিয়েছেন", signedBy: "অনুমোদন দিয়েছেন", netDiff: "মোট পার্থক্য", exceptionsCount: "ব্যতিক্রম",
  result: "ফলাফল", difference: "পার্থক্য", sourceRows: "উৎসের সারি", explanation: "ব্যাখ্যা",
  kind_exact: "মিলেছে", kind_tolerance: "ছাড়ের মধ্যে", kind_group: "মিলেছে (একাধিক)", kind_difference: "পার্থক্য",
  kind_left_only: "শুধু প্রথমটিতে", kind_right_only: "শুধু দ্বিতীয়টিতে",
  submitForSignOff: "অনুমোদনের জন্য জমা দিন", reconSubmitted: "অনুমোদনের জন্য জমা হয়েছে।", signOff: "অনুমোদন দিন",
  reconSigned: "অনুমোদিত হয়েছে।", returnReason: "কারণ (ফেরত দিতে আবশ্যক)", returnIt: "ফেরত দিন", reconReturned: "ফেরত দেওয়া হয়েছে।",
  notOwnRecon: "মিলকরণটি আপনি তৈরি করেছেন, তাই অন্য কাউকে অনুমোদন দিতে হবে।",
  layout: "রিপোর্টের লেআউট", tpl_sales_flash: "বিক্রির ফ্ল্যাশ", tpl_stock_position: "স্টকের অবস্থা",
  stockValue: "স্টকের মূল্য", low: "কম", outOfStock: "স্টক শেষ", negativeStock: "ঋণাত্মক (ডেটা দেখুন)",
  notInList: "SKU তালিকায় নেই", valueChange: "মূল্যের পরিবর্তন", stockAlerts: "স্টক সতর্কতা", closingQty: "শেষ পরিমাণ",
  reorderLevel: "পুনরায় অর্ডারের মাত্রা", alert_negative: "ঋণাত্মক", alert_zero: "স্টক শেষ", alert_low: "কম",
  tabSetup: "সেটআপ", branches: "শাখা", emailIn: "ইমেইলে জমার ঠিকানা", edit: "বদলান", addBranch: "শাখা যোগ করুন",
  saved: "সেভ হয়েছে।", users: "ইউজার", active: "জন সক্রিয়", role: "ভূমিকা", twoStep: "দুই ধাপ", access: "প্রবেশাধিকার", you: "আপনি",
  on: "চালু", off: "বন্ধ", deactivate: "বন্ধ করুন", activate: "চালু করুন", resetPassword: "নতুন পাসওয়ার্ড",
  resetTwoStep: "দুই ধাপ রিসেট", mfaReset: "দুই ধাপের সাইন-ইন রিসেট হয়েছে; পরের সাইন-ইনে ইউজার আবার সেট করবেন।",
  passwordOnce: "এই পাসওয়ার্ড এখনই ইউজারকে দিন; এটি আর দেখানো হবে না:", tempPassword: "অস্থায়ী পাসওয়ার্ড",
  generatePw: "তৈরি করুন", addUser: "ইউজার যোগ করুন",
  role_admin: "অ্যাডমিন", role_mis_officer: "MIS অফিসার", role_approver: "অনুমোদনকারী", role_submitter: "শাখার জমাদানকারী",
  role_viewer: "শুধু দেখার জন্য",
  reportTypes: "রিপোর্টের ধরন", fieldName: "ঘর", label: "কলামের নাম", type: "ধরন", onError: "ভুল হলে",
  skuList: "SKU তালিকায় থাকতে হবে", key: "অনন্য", remove: "বাদ দিন", addField: "ঘর যোগ করুন",
  type_text: "লেখা", type_number: "সংখ্যা", type_integer: "পূর্ণসংখ্যা", type_date: "তারিখ",
  sevBlock: "ফাইল ফেরত", sevWarn: "শুধু সতর্কতা",
  ruleTitle: "মিলিয়ে দেখা", ruleOn: "যাচাই করুন", factor: "মান", newReportType: "নতুন রিপোর্টের ধরন", create: "তৈরি করুন",
  fieldsHelp: "পরিবর্তন এখন থেকে আসা ফাইলে প্রযোজ্য; আগে আসা ফাইলের যাচাই আগের মতোই থাকে।",
  tabReports: "রিপোর্ট", generate: "রিপোর্ট তৈরি করুন", generated: "রিপোর্ট তৈরি হয়েছে, এখন অনুমোদনের অপেক্ষায়।",
  reportHelp: "তৈরি করা রিপোর্ট পাঠানোর আগে অন্য একজনকে অনুমোদন দিতে হবে।",
  noRuns: "এই তারিখের কোনো রিপোর্ট এখনো তৈরি হয়নি।", version: "সংস্করণ",
  run_pending_approval: "অনুমোদনের অপেক্ষায়", run_approved: "অনুমোদিত", run_rejected: "বাতিল",
  run_superseded: "নতুন সংস্করণে বদলানো", run_distributed: "পাঠানো হয়েছে",
  show: "সংখ্যাগুলো দেখুন", hide: "লুকান", generatedBy: "তৈরি করেছেন", decidedBy: "সিদ্ধান্ত", sentTo: "পাঠানো হয়েছে",
  branchesReported: "শাখার তথ্য এসেছে", todayTotal: "আজ", achievement: "অর্জন", days: "দিন",
  mtdTarget: "মাসের এ পর্যন্ত টার্গেট", notAccepted: "গৃহীত হয়নি", downloadExcel: "Excel ডাউনলোড", downloadPdf: "PDF ডাউনলোড", note: "মন্তব্য (বাতিলের জন্য আবশ্যক)",
  approve: "অনুমোদন দিন", reject: "বাতিল করুন", approvedMsg: "অনুমোদিত হয়েছে।", rejectedMsg: "বাতিল হয়েছে।",
  notOwn: "রিপোর্টটি আপনি তৈরি করেছেন, তাই অন্য কাউকে অনুমোদন দিতে হবে।", send: "প্রাপকদের পাঠান",
  sentMsg: "পাঠানো হয়েছে।", recipients: "প্রাপক (প্রতি লাইনে একটি ইমেইল)", save: "সেভ করুন", recipientsSaved: "প্রাপক সেভ হয়েছে।",
  tabMasters: "মাস্টার ডেটা", skuTitle: "পণ্য (SKU)", targetTitle: "মাসিক টার্গেট",
  skuHelp: "পুরো পণ্যের তালিকা আপলোড করুন। কোড বড়/ছোট হাতের অক্ষর না দেখে মেলানো হয়; কিছু মোছা হয় না।",
  targetHelp: "প্রতি শাখা ও মাসে একটি সারি। আবার আপলোড করলে ওই মাসের টার্গেট বদলে যায়।",
  template: "টেমপ্লেট ডাউনলোড", masterSaved: "সেভ হয়েছে", added: "টি নতুন", updated: "টি হালনাগাদ",
  masterNotSaved: "কিছুই সেভ হয়নি। নিচের সারিগুলো ঠিক করে আবার আপলোড করুন:",
  search: "খুঁজুন", skuCode: "কোড", name: "নাম", category: "ক্যাটাগরি", unitPrice: "একক দাম",
  month: "মাস", targetAmount: "টার্গেট", noTarget: "টার্গেট নেই",
};

export const STRINGS = { en, bn };
export type Strings = typeof en;

// Bangla for the server messages branch staff actually see; anything else is shown as sent.
const SERVER_BN: [RegExp, string][] = [
  [/^Only \.xlsx/, "শুধু .xlsx, .xls আর .csv ফাইল নেওয়া হয়"],
  [/^Files with macros/, "Macro থাকা ফাইল নেওয়া হয় না; সাধারণ .xlsx হিসেবে সেভ করুন"],
  [/^CSV must be saved as UTF-8/, "CSV ফাইলটি UTF-8 হিসেবে সেভ করুন (Excel: Save As > CSV UTF-8)"],
  [/^The file is empty/, "ফাইলটি খালি"],
  [/^The file is larger than (\d+) MB/, "ফাইলটি $1 MB-এর বেশি বড়"],
  [/^The Excel file is too large/, "Excel ফাইলটি খুলে দেখলে অনেক বড়"],
  [/^This is not a (valid|text)/, "ফাইলটি সঠিক Excel/CSV নয়"],
  [/^The report date is in the future/, "ভবিষ্যতের তারিখ দেওয়া যাবে না"],
  [/^Wrong email, password or code/, "ইমেইল, পাসওয়ার্ড বা কোড ভুল"],
  [/^Code does not match/, "কোড মেলেনি"],
  [/^Not allowed for your role/, "আপনার ভূমিকায় এটি করা যায় না"],
  [/^Too many failed sign-ins/, "অনেকবার ভুল সাইন-ইন হয়েছে। ১৫ মিনিট পরে আবার চেষ্টা করুন"],
  [/^The virus scanner is not available/, "ভাইরাস স্ক্যানার এখন চালু নেই। কয়েক মিনিট পরে আবার চেষ্টা করুন"],
  [/^The file was flagged by the virus scanner/, "ভাইরাস স্ক্যানার ফাইলটিতে সমস্যা পেয়েছে, তাই গ্রহণ করা হয়নি"],
];

export function serverText(t: Strings, message: string) {
  if (t.lang !== "bn") return message;
  for (const [re, bn] of SERVER_BN) {
    const m = re.exec(message);
    if (m) return bn.replace("$1", m[1] ?? "");
  }
  return message;
}

export function issueText(t: Strings, i: Issue) {
  const template = (t as Record<string, unknown>)[`i_${i.code}`];
  const text = (typeof template === "string" ? template : i.code)
    .replace(/\{(\w+)\}/g, (_, k: string) => String((i as unknown as Record<string, unknown>)[k] ?? ""));
  const where = [i.row ? `${t.row} ${i.row}` : "", i.field ?? ""].filter(Boolean).join(", ");
  const value = i.value ? ` “${i.value}”` : "";
  return where ? `${where}${value}: ${text}` : `${value ? value.trim() + ": " : ""}${text}`;
}

export const LangContext = createContext<Strings>(en);
export const useT = () => useContext(LangContext);

export const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export const time = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString(undefined, { hour: "2-digit", minute: "2-digit", day: "numeric", month: "short" }) : "—";
