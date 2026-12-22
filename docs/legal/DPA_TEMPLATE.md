# Data Processing Agreement (DRAFT TEMPLATE)

> **Draft for discussion, not legal advice.** It has not been reviewed by a lawyer. Before any customer signs it, have
> counsel qualified in Bangladesh law check it against the Personal Data Protection Act, 2026 (Act No. 63 of 2026) and
> its rules. Our research could not verify the Act's final wording on data localisation, cross-border transfer and data
> classification (see `research/SECURITY_AND_GOVERNANCE.md`); the clauses marked **[counsel]** depend on it.

**Between** [Customer company name], [address] ("Customer", the controller of the data)
**and** [Provider name], [address] ("Provider", processing the data on the Customer's behalf)
**Effective date:** [date] · **Service:** the MIS Platform (submission portal, validation, reports, approvals)

## 1. What is processed and why
1.1 Purpose: collecting the Customer's branch and department reports, validating them, building management reports, routing them for approval and sending them to the Customer's chosen recipients. The Provider processes data only for this purpose and on the Customer's documented instructions (the platform settings the Customer chooses count as instructions).
1.2 Data: business figures from uploaded files (sales, stock, production, deposits, headcount totals); user account data (name or email, role, branch, sign-in records); audit records of actions taken.
1.3 Personal data in scope: users' work email addresses and activity records; any personal data the Customer chooses to put in uploaded files. The Customer agrees not to upload data the service does not need (in particular national ID numbers, biometric data, salary or health data) unless a separate written addendum covers it. Headcount templates hold department totals only.

## 2. Provider's obligations
2.1 Confidentiality: only people who need access to run the service, bound by confidentiality, can access Customer data.
2.2 Security measures (current, may improve, never reduced without notice): separation of each customer's data enforced in the database (row-level security); encryption in transit (HTTPS); encrypted backups; two-step sign-in for administrators and approvers; role- and branch-based access; tamper-evident audit log; uploaded files checked for macros and malware; a second person must approve every report before it is sent.
2.3 Breach notice: the Provider tells the Customer without undue delay, and within [72] hours, after becoming aware of a breach affecting Customer data, with what is known and the steps taken. **[counsel: align with the Act's notification duty and timeline]**
2.4 Assistance: the Provider helps the Customer answer requests from people exercising their rights (access, correction, deletion) and with any impact assessment, at [no cost / agreed rates].
2.5 Sub-processors: hosting [provider, country]; email delivery [provider]; optional and off by default: AI features (Anthropic, United States) and WhatsApp delivery (Meta). Optional ones are used only if the Customer turns them on in writing or in Setup. The Provider gives [30] days' notice before adding or changing a sub-processor; the Customer may object. **[counsel: cross-border transfer conditions]**

## 3. Where data is kept **[counsel]**
3.1 Primary hosting: [country / data centre]. Backups: [location]. With AI turned on, only column names, figure names and computed totals are sent to the AI provider, never file rows; each call is logged.

## 4. Retention and deletion
4.1 Raw uploaded files: deleted automatically after the period the Customer sets (default 90 days, 30 to 3650). Figures, reports and audit records: kept for the contract term and [N] days after, unless the Customer asks for earlier deletion.
4.2 At the end of the contract the Provider returns the Customer's data in a common format (Excel/CSV, report files) on request within [30] days, then deletes it, including from backups within [the backup rotation period], and confirms deletion in writing. Audit records needed to meet legal obligations may be kept as the law requires.

## 5. Audit
5.1 The Customer's administrators can see the audit log of all actions and check its integrity at any time. The Provider gives reasonable information to show compliance with this agreement, [once a year / on reasonable notice].

## 6. Liability and term
6.1 [As in the main service agreement.] 6.2 This agreement lasts as long as the Provider processes Customer data.

Signed for the Customer: ______________ Date: ______
Signed for the Provider: ______________ Date: ______
