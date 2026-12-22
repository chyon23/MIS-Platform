import { createContext, useContext } from "react";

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
];

export function serverText(t: Strings, message: string) {
  if (t.lang !== "bn") return message;
  for (const [re, bn] of SERVER_BN) {
    const m = re.exec(message);
    if (m) return bn.replace("$1", m[1] ?? "");
  }
  return message;
}

export const LangContext = createContext<Strings>(en);
export const useT = () => useContext(LangContext);

export const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export const time = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString(undefined, { hour: "2-digit", minute: "2-digit", day: "numeric", month: "short" }) : "—";
