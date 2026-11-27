/**
 * Legal document content.
 *
 * Text in square brackets is a placeholder for the operator to supply (legal
 * entity, registered address, contact, grievance officer, jurisdiction). The
 * version strings must match the backend registry in
 * `app/modules/legal/documents.py`; bump both when a document changes.
 */

export const TERMS_VERSION = "2026-11-27";
export const PRIVACY_VERSION = "2026-11-27";

export interface LegalSection {
  id: string;
  heading: string;
  paragraphs?: string[];
  bullets?: string[];
}

export interface LegalDocument {
  key: "terms" | "privacy" | "cookies";
  title: string;
  path: string;
  version: string;
  lastUpdated: string;
  summary: string;
  sections: LegalSection[];
}

export const PRIVACY_POLICY: LegalDocument = {
  key: "privacy",
  title: "Privacy Policy",
  path: "/privacy-policy",
  version: PRIVACY_VERSION,
  lastUpdated: "27 November 2026",
  summary:
    "What RuleTrace stores, why it stores it, how long it keeps it, and the choices you have.",
  sections: [
    {
      id: "who-we-are",
      heading: "1. Who we are",
      paragraphs: [
        "RuleTrace is an informational service that presents tracked scholarship and education-scheme rules together with the official documents they come from. It is operated by [OPERATOR: legal entity name], [OPERATOR: registered address] (\"RuleTrace\", \"we\", \"us\").",
        "For privacy questions, contact [OPERATOR: privacy contact email]. Where applicable law requires a grievance or data protection officer, that person can be reached at [OPERATOR: grievance officer name and contact].",
        "This policy describes the current implementation of the service. It is a factual description of our practices, not a certification by any regulator.",
      ],
    },
    {
      id: "scope",
      heading: "2. Scope",
      paragraphs: [
        "This policy covers personal data processed through the RuleTrace web application, its API and any related support channel. It does not cover third-party websites you reach through links, including the official portals that publish scheme rules.",
      ],
    },
    {
      id: "data-you-give",
      heading: "3. Information you give us",
      bullets: [
        "Account details: email address, an optional display name, and a password. Passwords are stored only as salted hashes; we never store or log the plain password.",
        "Saved schemes: the schemes you choose to follow, so they can appear in your workspace.",
        "Impact profiles: the facts you enter (for example level of study, income band, category or state), the version of the consent you gave for that profile, and when you saved it.",
        "Impact reports: the assessments generated from a saved profile, including the outcome class, the reasons produced and the rules that were evaluated.",
        "Communications: anything you send us through the support address, if you choose to write.",
      ],
    },
    {
      id: "data-created",
      heading: "4. Information created when you use the service",
      bullets: [
        "Session records: an opaque session token is issued at sign-in. Only a SHA-256 hash of that token is stored on the server, along with its creation and expiry time. The token itself is kept in your browser.",
        "Notifications: in-app notices generated when a scheme you follow is reviewed or a rule change is verified.",
        "Audit events: a hash-chained log of security-relevant actions (sign-in, registration, review decisions, legal acceptance, deletion). Audit entries identify an account by a pseudonymous reference such as user:<id> and record a role and a reason, not your email address or password.",
        "Technical request logs: request identifier, endpoint, HTTP status and timing, used to diagnose failures and investigate abuse. We do not operate analytics, advertising, session-replay or fingerprinting technology.",
      ],
    },
    {
      id: "data-not-collected",
      heading: "5. Information we do not collect",
      paragraphs: [
        "We do not ask for and do not want government identifiers, caste or category certificates, bank details, income documents, uploaded identity papers, precise location, contact lists or biometric data. The impact profile asks only for the facts needed to compare a scheme's conditions, and you choose what to enter.",
        "RuleTrace sets no advertising or analytics cookies and does not sell personal data.",
      ],
    },
    {
      id: "cookies",
      heading: "6. Cookies and local storage",
      paragraphs: [
        "RuleTrace sets no HTTP cookies. The browser stores a small number of local and session storage entries: your session token, an administrator token for the current tab if you are a reviewer, your cookie consent decision, and — only if you allow functional storage — your Discover filter preferences.",
        "The Cookie Policy explains each entry, its purpose and how to withdraw consent. Optional storage is never written before you allow it.",
      ],
    },
    {
      id: "purposes",
      heading: "7. Why we use your information",
      bullets: [
        "To create and secure your account, authenticate sessions and keep you signed in.",
        "To provide the workspace you asked for: saved schemes, notifications, impact profiles and reports, and data export.",
        "To record acceptance of the Terms of Service and this Privacy Policy, so we can show which version you agreed to and when.",
        "To maintain the integrity of the audit log and investigate security incidents or misuse.",
        "To comply with legal obligations that apply to us, and to establish or defend legal claims.",
      ],
    },
    {
      id: "legal-bases",
      heading: "8. Legal bases",
      paragraphs: [
        "Where the EU or UK GDPR applies, we rely on: performance of a contract (providing the account and workspace you requested); consent (functional browser storage and, where required, the impact profile consent you give before saving a profile); legitimate interests (keeping the service secure, preventing abuse and maintaining audit integrity); and legal obligation.",
        "Where India's Digital Personal Data Protection Act, 2023 applies, we process personal data on the basis of your consent, given by an affirmative action when you register and when you save a profile, and for the limited purposes described in this policy. Consent is not bundled with optional marketing: RuleTrace sends no marketing.",
      ],
    },
    {
      id: "sharing",
      heading: "9. Sharing and processors",
      paragraphs: [
        "We do not sell personal data. We share it only with service providers who process it on our instructions and only as needed to run the service, principally our hosting and database provider [OPERATOR: hosting provider and region]. Those providers are bound by their own data-processing terms.",
        "The public site requests typefaces from Google Fonts (fonts.googleapis.com and fonts.gstatic.com). That request discloses your IP address and browser details to Google. We do not embed social widgets, advertising pixels or third-party analytics.",
        "We may disclose information where required by law, to respond to a valid legal request, or to protect the rights, safety and security of users or the service. Because audit records are pseudonymous, a deletion request does not erase the audit trail described in section 15.",
      ],
    },
    {
      id: "transfers",
      heading: "10. International transfers",
      paragraphs: [
        "The service and its database are hosted in the region configured by the operator, currently [OPERATOR: hosting region]. If data is transferred outside your country, we rely on an appropriate transfer mechanism and contractual safeguards with the processor. Google Fonts requests are made directly by your browser to Google under Google's own terms.",
      ],
    },
    {
      id: "retention",
      heading: "11. Retention",
      bullets: [
        "Account, saved schemes, notifications, profiles and reports: retained while your account exists, then removed when you delete the account.",
        "Session records: until expiry (currently seven days) or until you sign out; expired records are periodically cleared.",
        "Legal acceptance records: retained while the account exists, and removed when the account is deleted. The audit entry recording that acceptance remains, in pseudonymous form.",
        "Audit events and technical logs: retained for security and integrity purposes for [OPERATOR: retention period, for example 12 months] and then purged, except where a longer period is required to investigate an incident or comply with law.",
      ],
    },
    {
      id: "security",
      heading: "12. Security",
      paragraphs: [
        "Passwords are hashed with a memory-hard algorithm. Session and administrator tokens are stored as hashes. Access to applicant data is scoped to the authenticated account, and review actions require an administrator token. The audit log is hash-chained so that alterations can be detected.",
        "No system is perfectly secure. We cannot guarantee that unauthorised access will never occur, and we do not claim any security certification. If you believe your account has been compromised, contact [OPERATOR: privacy contact email].",
      ],
    },
    {
      id: "rights",
      heading: "13. Your rights",
      bullets: [
        "Access and portability: download a machine-readable export of your account data from Privacy settings inside the app.",
        "Correction: update your display name and account details in the app, or ask us to correct data you cannot edit.",
        "Erasure: delete your account from Privacy settings. The effect is described in section 15.",
        "Withdrawal of consent: change or withdraw optional storage consent at any time in Cookie settings. Withdrawing functional consent deletes the stored filter preferences.",
        "Objection and restriction: contact us if you believe processing is unlawful or excessive.",
        "Complaint: complain to us first, and to your local data protection authority if you are not satisfied. In India, the Data Protection Board of India is the relevant body once the DPDP Act framework is in force.",
      ],
      paragraphs: [
        "These rights are not absolute; some are subject to legal exceptions, such as records we must keep to defend legal claims or to maintain security.",
      ],
    },
    {
      id: "exercise-rights",
      heading: "14. Exercising your rights",
      paragraphs: [
        "Export and deletion are self-service in Privacy settings: the export is generated from your authenticated session, and deletion requires your password and an explicit typed confirmation. For anything else, write to [OPERATOR: privacy contact email]. We may need to verify that the request comes from the account holder.",
        "We aim to respond within the period required by applicable law, and normally within 30 days.",
      ],
    },
    {
      id: "deletion",
      heading: "15. Account deletion and what is retained",
      paragraphs: [
        "Deleting your account removes the account record, its sessions, saved schemes, notifications, legal acceptance records, impact profiles, saved scholarships, impact assessments and their factor records from the live database.",
        "The audit log is retained. Audit entries identify you only by a pseudonymous reference (user:<id>) and record the action, role and reason — never your email address, display name or password. This retention exists so that review decisions and security events remain verifiable; it is not used to reconstruct your account.",
        "Backups are retained on a rolling schedule by the hosting provider and are not selectively editable. Data removed from the live database is therefore not immediately removed from every backup copy; it is overwritten or expires as backups rotate. We do not promise instantaneous or complete erasure from backups.",
      ],
    },
    {
      id: "children",
      heading: "16. Children",
      paragraphs: [
        "RuleTrace is intended for people aged 18 or over. We do not knowingly collect data from children. If you believe a child has created an account, contact us and we will remove it.",
      ],
    },
    {
      id: "automated",
      heading: "17. Automated processing",
      paragraphs: [
        "RuleTrace compares facts you provide with conditions extracted from official documents. This produces an informational report with an outcome class, a reason and the rules evaluated. It does not make or recommend an eligibility decision, does not create a legal effect, and is not used to profile you for advertising or to rank you against other people.",
        "Every published rule is expected to carry a human review decision; review decisions are made by people, not by the report.",
      ],
    },
    {
      id: "india-dpdp",
      heading: "18. India: Digital Personal Data Protection Act, 2023",
      paragraphs: [
        "If you are in India, the Digital Personal Data Protection Act, 2023 (DPDP Act) may apply to the processing described here. In that case: you are the Data Principal; [OPERATOR: legal entity name] is the Data Fiduciary; the purposes are those listed in section 7; and your consent is obtained through a clear affirmative action, with the notice given before or alongside the collection.",
        "You may withdraw consent at any time, request correction or erasure, and nominate another person to exercise your rights in the event of death or incapacity. Withdrawal does not affect processing already carried out, and it may mean the account can no longer be provided.",
        "We do not process personal data for unsolicited marketing, do not sell it, and do not use it for behavioural monitoring or targeted advertising. Cross-border storage, breach notification duties, consent-manager registration and the operational rules under the DPDP Act depend on rules and commencement notifications that may not yet be fully in force; this section should be reviewed by qualified Indian counsel before launch.",
      ],
    },
    {
      id: "changes-contact",
      heading: "19. Changes, complaints and contact",
      paragraphs: [
        "When this policy changes materially we publish a new version, update the version date, and ask signed-in users to accept it before continuing. The version you accepted is recorded with a timestamp.",
        "Questions or complaints: [OPERATOR: privacy contact email]. Postal address: [OPERATOR: registered address]. We will try to resolve the issue directly; you may also complain to your local supervisory authority or, in India, the Data Protection Board of India.",
      ],
    },
  ],
};

export const TERMS_OF_SERVICE: LegalDocument = {
  key: "terms",
  title: "Terms of Service",
  path: "/terms-of-service",
  version: TERMS_VERSION,
  lastUpdated: "27 November 2026",
  summary: "The agreement that governs your use of RuleTrace, an informational tool.",
  sections: [
    {
      id: "acceptance",
      heading: "1. Acceptance of these terms",
      paragraphs: [
        "By creating an account or using RuleTrace you agree to these Terms of Service and to the Privacy Policy. If you do not agree, do not create an account and do not use the service.",
        "You confirm that you have the legal capacity to enter into this agreement. If you use RuleTrace on behalf of an organisation, you confirm that you are authorised to bind it.",
      ],
    },
    {
      id: "eligibility",
      heading: "2. Eligibility",
      paragraphs: [
        "You must be at least 18 years old to create an account. The service is not directed at children.",
      ],
    },
    {
      id: "accounts",
      heading: "3. Accounts and security",
      bullets: [
        "Provide an email address you control and an accurate password. One account per person.",
        "Keep your password confidential. You are responsible for activity under your account, except where it results from our failure.",
        "Do not share accounts or administrator tokens. Administrator access is limited to named reviewers and is separately authorised.",
        "Tell us promptly at [OPERATOR: privacy contact email] if you suspect unauthorised access.",
      ],
    },
    {
      id: "acceptable-use",
      heading: "4. Acceptable use",
      paragraphs: [
        "You may use RuleTrace for personal, non-commercial research, and for internal professional use that respects these terms. You must not:",
      ],
      bullets: [
        "attempt to access another person's account, data or the administrator interface without authorisation;",
        "probe, scan or test the security of the service, or bypass rate limits, except with our written permission;",
        "scrape, mirror or bulk-download content in a way that degrades the service or disregards robots directives;",
        "introduce malware, or use the service to harass, defraud or mislead anyone;",
        "upload special-category or government identity data into free-text fields;",
        "misrepresent RuleTrace output as an official eligibility decision or as legal advice.",
      ],
    },
    {
      id: "informational",
      heading: "5. Informational service; not legal advice",
      paragraphs: [
        "RuleTrace is an informational tool. It is not a law firm, does not provide legal advice, and does not create a lawyer-client relationship. The reports explain tracked rule conditions and their sources; they are not a substitute for reading the official notification or obtaining advice from a qualified professional.",
      ],
    },
    {
      id: "no-decisions",
      heading: "6. No eligibility decisions and no government affiliation",
      paragraphs: [
        "RuleTrace does not determine, guarantee or apply for eligibility, admission, scholarships or benefits, and does not file anything on your behalf. We are not affiliated with, endorsed by, or acting for any government department, board or administering body. Always confirm requirements with the official authority.",
      ],
    },
    {
      id: "sources",
      heading: "7. Sources, accuracy and verification",
      paragraphs: [
        "Rules are extracted from documents we identify as official and are expected to carry a human review decision before publication. Documents change, extraction can be incomplete, and a summary can lag behind an amendment. Published rules record their source, page and quoted text so you can check them.",
        "We do not warrant that every rule, date or condition is complete or current. You are responsible for verifying anything that matters to you against the official source.",
      ],
    },
    {
      id: "your-content",
      heading: "8. Your content and impact profiles",
      paragraphs: [
        "You retain ownership of the facts you enter. You grant us a limited licence to store and process them to produce your reports, secure the service, and maintain the audit trail described in the Privacy Policy. Do not enter other people's personal data without their permission.",
        "You are responsible for the accuracy of the facts you provide. A report is only as good as its inputs.",
      ],
    },
    {
      id: "ip",
      heading: "9. Intellectual property",
      paragraphs: [
        "The RuleTrace name, interface, methodology, code and editorial content are owned by [OPERATOR: legal entity name] or its licensors. Official documents and government notifications quoted in the service remain the property of their publishers and are reproduced for reference and review.",
        "These terms do not transfer any ownership to you.",
      ],
    },
    {
      id: "licence",
      heading: "10. Licence to use the service",
      paragraphs: [
        "We grant you a personal, non-exclusive, non-transferable, revocable licence to use RuleTrace in accordance with these terms. You may quote short extracts of reports with attribution, but you may not resell, rebrand or systematically republish the service or its dataset.",
      ],
    },
    {
      id: "availability",
      heading: "11. Availability and changes to the service",
      paragraphs: [
        "The service is provided on an as-available basis. We may add, change, suspend or withdraw features, including scheme records that are no longer maintained, without notice. We do not guarantee uninterrupted or error-free operation, and maintenance or incidents may cause downtime.",
      ],
    },
    {
      id: "third-parties",
      heading: "12. Third-party services and links",
      paragraphs: [
        "The service links to official sources and may load web fonts from Google. Those third parties operate under their own terms and privacy practices. We are not responsible for their content, availability or processing.",
      ],
    },
    {
      id: "disclaimers",
      heading: "13. Disclaimers",
      paragraphs: [
        "To the maximum extent permitted by law, the service is provided \"as is\" and \"as available\", without warranties of any kind, express or implied, including merchantability, fitness for a particular purpose, accuracy and non-infringement. Nothing in these terms excludes a warranty or right that cannot lawfully be excluded, including your statutory consumer rights.",
      ],
    },
    {
      id: "liability",
      heading: "14. Limitation of liability",
      paragraphs: [
        "To the maximum extent permitted by law, [OPERATOR: legal entity name] is not liable for indirect, incidental, special, consequential or punitive damages, or for lost opportunities, benefits, data or profits, arising from your use of or reliance on the service.",
        "Our aggregate liability for all claims relating to the service is limited to [OPERATOR: amount, for example INR 5,000] or the amount you paid us in the twelve months before the claim, whichever is greater. Nothing limits liability for fraud, wilful misconduct, death or personal injury caused by negligence, or any liability that cannot be limited by law.",
      ],
    },
    {
      id: "indemnity",
      heading: "15. Indemnity",
      paragraphs: [
        "To the extent permitted by law, you agree to indemnify [OPERATOR: legal entity name] against claims, losses and reasonable costs arising from your breach of these terms, your misuse of the service, or content you submit that infringes another person's rights.",
      ],
    },
    {
      id: "termination",
      heading: "16. Suspension and termination",
      paragraphs: [
        "You may stop using the service and delete your account at any time in Privacy settings. We may suspend or terminate access where these terms are breached, where required by law, or where necessary to protect users or the service. Where reasonable, we will explain the reason and allow you to export your data first.",
        "Sections that by their nature should survive termination — including intellectual property, disclaimers, liability, indemnity and governing law — continue to apply.",
      ],
    },
    {
      id: "privacy",
      heading: "17. Privacy",
      paragraphs: [
        "Our processing of personal data is described in the Privacy Policy and the Cookie Policy, which form part of these terms. Optional browser storage is used only with your consent.",
      ],
    },
    {
      id: "changes",
      heading: "18. Changes to these terms",
      paragraphs: [
        "We may update these terms. Material changes are published as a new version, and signed-in users are asked to accept the new version before continuing. The version accepted, and when, is recorded. If you do not accept a new version you may stop using the service and delete your account.",
      ],
    },
    {
      id: "law",
      heading: "19. Governing law and disputes",
      paragraphs: [
        "These terms are governed by the laws of [OPERATOR: jurisdiction, for example India], without regard to conflict-of-law rules. Courts at [OPERATOR: city] have exclusive jurisdiction, subject to any mandatory consumer-protection rights you have where you live.",
        "Before starting formal proceedings, contact us at [OPERATOR: privacy contact email] so we can try to resolve the issue. If you are a consumer in the EU or UK, you may also use your local courts and consumer bodies.",
      ],
    },
    {
      id: "contact",
      heading: "20. Contact",
      paragraphs: [
        "Questions about these terms: [OPERATOR: privacy contact email]. Operator: [OPERATOR: legal entity name], [OPERATOR: registered address].",
      ],
    },
  ],
};

export const COOKIE_POLICY: LegalDocument = {
  key: "cookies",
  title: "Cookie Policy",
  path: "/cookie-policy",
  version: PRIVACY_VERSION,
  lastUpdated: "27 November 2026",
  summary:
    "RuleTrace sets no cookies. This page lists every browser storage entry and how to control it.",
  sections: [
    {
      id: "what-are-cookies",
      heading: "1. Cookies and similar storage",
      paragraphs: [
        "Cookies are small files a site asks the browser to store. Local storage and session storage are similar browser mechanisms that keep values on your device. RuleTrace uses local and session storage, but sets no HTTP cookies.",
      ],
    },
    {
      id: "our-position",
      heading: "2. Our position",
      paragraphs: [
        "There are no advertising, analytics, attribution or session-replay technologies in RuleTrace. We do not embed social widgets, tracking pixels or third-party scripts. The only third-party request the public site makes is for web fonts from Google Fonts, which does not set a RuleTrace cookie but does disclose your IP address to Google.",
        "Because there are no analytics or marketing technologies, this policy does not offer toggles for categories that do not exist. Inventing empty toggles would be misleading.",
      ],
    },
    {
      id: "strictly-necessary",
      heading: "3. Strictly necessary storage (always on)",
      bullets: [
        "ruletrace.session.v1 — localStorage. Your session token and basic account details, so you stay signed in. Removed when you sign out. Expires with the session token (seven days).",
        "ruletrace.admin-token.v1 — sessionStorage. An administrator token held for the current tab only. Removed when the tab closes or you clear it.",
        "ruletrace.cookie-consent.v1 — localStorage. Your consent decision, its version and timestamp, so the banner is not shown on every visit. Retained until you clear it or consent is reset.",
      ],
      paragraphs: [
        "These entries are required for the service you requested to work. They cannot be switched off through the preference centre, but you can clear them in your browser, which signs you out.",
      ],
    },
    {
      id: "functional",
      heading: "4. Functional storage (optional)",
      bullets: [
        "ruletrace.prefs.v1 — localStorage. Remembers the level and status filters you selected on Discover. Written only after you allow functional storage, and deleted when you withdraw that consent.",
      ],
    },
    {
      id: "analytics-marketing",
      heading: "5. Analytics and marketing",
      paragraphs: [
        "None. RuleTrace does not measure behaviour with third-party analytics, does not build advertising profiles and does not send marketing email.",
      ],
    },
    {
      id: "control",
      heading: "6. Your choices",
      paragraphs: [
        "Use Cookie settings in the footer or in Privacy settings to accept all storage, reject optional storage, or choose categories. Rejecting optional storage leaves the product fully usable; it only means your Discover filters are not remembered.",
        "You can also delete stored entries through your browser's site-data controls. Blocking strictly necessary storage will prevent sign-in from persisting.",
        "Withdrawing consent stops future optional storage and removes what was stored. It does not affect processing that already happened.",
      ],
    },
    {
      id: "changes",
      heading: "7. Changes and contact",
      paragraphs: [
        "If we introduce a new optional technology, we will update this policy, bump the consent version, and ask again before it is used. Questions: [OPERATOR: privacy contact email].",
      ],
    },
  ],
};

export const LEGAL_DOCUMENTS = [TERMS_OF_SERVICE, PRIVACY_POLICY, COOKIE_POLICY];
