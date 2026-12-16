'use client';

import React, { createContext, useContext, useEffect, useState } from 'react';

export type UiLanguage = 'en' | 'hi' | 'bn';

const TRANSLATIONS = {
  en: {
    appName: 'Disaster Response Intelligence',
    citizenPortal: 'Citizen Portal',
    controlRoom: 'Control Room',
    disclaimer:
      'This is a decision-support prototype, not a real emergency service. AI-generated assessments and recommendations require human verification. This application does not dispatch emergency services.',
    signOut: 'Sign Out',
    sessionActive: '8h Server Session Active',
    userLoginTitle: 'Emergency Response Sign In',
    userLoginSubtitle:
      'Enter your credentials to continue. Your authorized workspace loads automatically.',
    adminLoginTitle: 'Emergency Response Sign In',
    adminLoginSubtitle:
      'Enter your credentials to continue. Your authorized workspace loads automatically.',
    identifierLabel: 'User ID or Name',
    phoneLabel: 'Phone Number (optional)',
    usernameLabel: 'Operator Username',
    passcodeLabel: 'Operator Passcode',
    signInBtn: 'Sign In',
    startVoiceTitle: 'Voice Hotline (Pooja)',
    startVoiceDesc:
      'Speak in English, Hindi, Bengali, Hinglish, or Banglish. Pooja collects your details and walks through crisis triage questions.',
    startVoiceBtn: 'Connect to Pooja (Voice)',
    textReportTitle: 'Text Incident Report',
    textReportDesc:
      'Prefer typing? Report your emergency in English, Hindi, Bengali, or mixed language.',
    textReportPlaceholder:
      'Describe what happened, location/landmark, people affected, injuries, or resources needed...',
    submitReportBtn: 'Submit Incident Report',
    myReportsTitle: 'Your Reported Incidents',
    noReportsYet: 'No incidents submitted in this session yet.',
    overviewTotal: 'Total Incidents',
    overviewCritical: 'Critical',
    overviewHigh: 'High Priority',
    overviewPending: 'Needs Verification',
    overviewConfirmed: 'Confirmed',
    overviewRejected: 'Rejected',
    priorityQueue: 'Priority Queue',
    verifiedMap: 'Verified Locations Map',
    trustPanel: 'Trust & Evaluation',
    simulateNight: 'Simulate Night',
    allPriorities: 'All Priorities',
    includeSimulated: 'Show Simulated',
    searchPlaceholder: 'Search ticket, location, message...',
    affected: 'Affected',
    injuries: 'Injuries',
    confidence: 'Confidence',
    reportsCount: 'Reports',
    priorityReason: 'Priority Reason',
    originalMessage: 'Original Citizen Message',
    locationEvidence: 'Location Evidence',
    suggestedResources: 'Suggested Resources (Not Dispatched)',
    auditTrail: 'Audit History',
    priorityHistory: 'Priority History',
    duplicateLinks: 'Duplicate Relationships',
    confirmAction: 'Confirm',
    confirmWithMapAction: 'Confirm & Verify Map Pin',
    editAction: 'Edit',
    rejectAction: 'Reject',
    rejectConfirmTitle: 'Reject Incident Report?',
    rejectConfirmDesc:
      'The incident will be marked REJECTED and retained in the audit log (never deleted). Provide a brief reason.',
    rejectReasonLabel: 'Rejection Reason',
    saveChanges: 'Save Changes',
    cancel: 'Cancel',
    selectIncidentPrompt:
      'Select an incident from the priority queue to inspect evidence, resources, and audit history.',
    mapRuleNote:
      'Safety Policy: Only incidents with HUMAN_VERIFIED coordinates appear on this map. Unverified, guessed, or unknown locations are excluded.',
    noVerifiedMarkers: 'No HUMAN_VERIFIED incident markers yet.',
    simulatedTag: 'SIMULATED',
    evaluationEmpty:
      'No evaluation run recorded yet. Run the labelled benchmark in Phase 9 to view measured extraction, priority, and grounding metrics.',
    simulationHint:
      'Simulate Night replays a labelled synthetic disaster dataset through the live 5-stage pipeline.',
    startSimulation: 'Start Replay',
    pauseSimulation: 'Pause',
    resumeSimulation: 'Resume',
    stepNext: 'Step Next',
    resetSimulation: 'Reset Simulated',
    replaySpeed: 'Replay Speed',
    simulationSummary: 'Simulation Summary',
    runEvaluation: 'Run Measured Evaluation',
    runningEvaluation: 'Evaluating 5-stage pipeline...',
    extractionAccuracy: 'Extraction Accuracy',
    priorityAgreement: 'Priority Agreement',
    locationAccuracy: 'Location Extraction',
    duplicatePrecision: 'Duplicate Precision',
    hallucinationRate: 'Hallucination / Unsupported Rate',
    nullPreservation: 'Null Preservation',
    promptInjectionDefence: 'Prompt Injection Defence',
    mistakeBreakdown: 'Mistake Breakdown',
    metricDefinitions: 'Metric Definitions',
    callPhoneBtn: 'Call Me',
    callPhonePlaceholder: '+919876543210',
    cookiePreferenceTitle: 'Session Cookie Preference',
    acceptCookieLabel: 'Accept 8-hour Cookie',
    rejectCookieLabel: 'Reject Cookie (Tab-Only)',
    acceptCookieHint: 'Remembers your session for 8 hours in an HttpOnly cookie.',
    rejectCookieHint: 'No browser cookie stored. Session stays in tab memory and ends on refresh.',
    cookieTabOnlyBadge: 'Cookie Rejected (Tab-Only)',
    userPasscodeLabel: 'Passcode',
    userPasscodePlaceholder: 'Enter passcode',
    languageLabel: 'Display Language',
    dismissWarning: 'Dismiss warning',
    cookieBannerMsg:
      'We use a single essential 8-hour HttpOnly session-id cookie to keep you signed in.',
  },
  hi: {
    appName: 'आपदा प्रतिक्रिया नियंत्रण मंच',
    citizenPortal: 'नागरिक पोर्टल',
    controlRoom: 'नियंत्रण कक्ष',
    disclaimer:
      'यह एक निर्णय-सहायता प्रोटोटाइप है, वास्तविक आपातकालीन सेवा नहीं। एआई द्वारा किए गए आकलन और सुझावों के लिए मानव सत्यापन आवश्यक है। यह एप्लिकेशन आपातकालीन सेवाएँ डिस्पैच नहीं करता।',
    signOut: 'लॉग आउट',
    sessionActive: '8 घंटे का सर्वर सत्र सक्रिय',
    userLoginTitle: 'आपातकालीन साइन इन',
    userLoginSubtitle: 'जारी रखने के लिए अपने विवरण दर्ज करें। आपका अधिकृत डैशबोर्ड स्वतः खुलेगा।',
    adminLoginTitle: 'आपातकालीन साइन इन',
    adminLoginSubtitle: 'जारी रखने के लिए अपने विवरण दर्ज करें। आपका अधिकृत डैशबोर्ड स्वतः खुलेगा।',
    identifierLabel: 'यूज़र आईडी या नाम',
    phoneLabel: 'फ़ोन नंबर (वैकल्पिक)',
    usernameLabel: 'ऑपरेटर यूज़रनेम',
    passcodeLabel: 'ऑपरेटर पासकोड',
    signInBtn: 'लॉग इन करें',
    startVoiceTitle: 'वॉइस हेल्पलाइन (पूजा)',
    startVoiceDesc:
      'अंग्रेज़ी, हिंदी, बंगाली, हिंग्लिश या बंगलिश में बोलें। पूजा आपका विवरण लेकर संकट संबंधी प्रश्न पूछेगी।',
    startVoiceBtn: 'पूजा से बात करें (वॉइस)',
    textReportTitle: 'टेक्स्ट घटना रिपोर्ट',
    textReportDesc:
      'टाइप करना पसंद करते हैं? अंग्रेज़ी, हिंदी, बंगाली या मिश्रित भाषा में रिपोर्ट दर्ज करें।',
    textReportPlaceholder:
      'क्या हुआ, स्थान/लैंडमार्क, प्रभावित लोग, घायल या आवश्यक सहायता लिखें...',
    submitReportBtn: 'रिपोर्ट सबमिट करें',
    myReportsTitle: 'आपकी दर्ज की गई घटनाएँ',
    noReportsYet: 'इस सत्र में अभी तक कोई रिपोर्ट दर्ज नहीं हुई है।',
    overviewTotal: 'कुल घटनाएँ',
    overviewCritical: 'गंभीर (Critical)',
    overviewHigh: 'उच्च प्राथमिकता',
    overviewPending: 'सत्यापन लंबित',
    overviewConfirmed: 'पुष्ट (Confirmed)',
    overviewRejected: 'अस्वीकृत',
    priorityQueue: 'प्राथमिकता कतार',
    verifiedMap: 'सत्यापित मानचित्र',
    trustPanel: 'विश्वास एवं मूल्यांकन',
    simulateNight: 'सिमुलेट नाइट',
    allPriorities: 'सभी प्राथमिकताएँ',
    includeSimulated: 'सिमुलेटेड दिखाएँ',
    searchPlaceholder: 'टिकट, स्थान, संदेश खोजें...',
    affected: 'प्रभावित',
    injuries: 'घायल',
    confidence: 'विश्वास स्तर',
    reportsCount: 'रिपोर्ट्स',
    priorityReason: 'प्राथमिकता कारण',
    originalMessage: 'मूल नागरिक संदेश',
    locationEvidence: 'स्थान साक्ष्य',
    suggestedResources: 'सुझाए गए संसाधन (डिस्पैच नहीं)',
    auditTrail: 'ऑडिट इतिहास',
    priorityHistory: 'प्राथमिकता इतिहास',
    duplicateLinks: 'डुप्लिकेट संबंध',
    confirmAction: 'पुष्टि करें',
    confirmWithMapAction: 'पुष्टि और मानचित्र सत्यापन',
    editAction: 'संपादित करें',
    rejectAction: 'अस्वीकार करें',
    rejectConfirmTitle: 'घटना रिपोर्ट अस्वीकार करें?',
    rejectConfirmDesc:
      'रिपोर्ट को REJECTED चिह्नित किया जाएगा और ऑडिट लॉग में सुरक्षित रखा जाएगा। कारण लिखें।',
    rejectReasonLabel: 'अस्वीकृति का कारण',
    saveChanges: 'परिवर्तन सहेजें',
    cancel: 'रद्द करें',
    selectIncidentPrompt:
      'साक्ष्य, संसाधन सुझाव और ऑडिट इतिहास देखने के लिए कतार से एक घटना चुनें।',
    mapRuleNote:
      'सुरक्षा नीति: केवल HUMAN_VERIFIED निर्देशांक वाली घटनाएँ मानचित्र पर दिखाई जाती हैं। असत्यापित स्थान छिपाए जाते हैं।',
    noVerifiedMarkers: 'अभी तक कोई HUMAN_VERIFIED मानचित्र पिन नहीं है।',
    simulatedTag: 'सिमुलेटेड',
    evaluationEmpty:
      'अभी तक कोई मूल्यांकन रन दर्ज नहीं है। मापे गए आँकड़े देखने के लिए चरण 9 मूल्यांकन चलाएँ।',
    simulationHint:
      'सिमुलेट नाइट लेबल किए गए सिंथेटिक डेटासेट को वास्तविक 5-चरणीय पाइपलाइन के माध्यम से रीप्ले करता है।',
    startSimulation: 'रीप्ले शुरू करें',
    pauseSimulation: 'रोकें',
    resumeSimulation: 'जारी रखें',
    stepNext: 'अगला चरण',
    resetSimulation: 'सिमुलेशन रीसेट करें',
    replaySpeed: 'रीप्ले गति',
    simulationSummary: 'सिमुलेशन सारांश',
    runEvaluation: 'मापा गया मूल्यांकन चलाएँ',
    runningEvaluation: '5-चरणीय पाइपलाइन का मूल्यांकन हो रहा है...',
    extractionAccuracy: 'निष्कर्षण सटीकता',
    priorityAgreement: 'प्राथमिकता सहमति',
    locationAccuracy: 'स्थान निष्कर्षण',
    duplicatePrecision: 'डुप्लिकेट सटीकता',
    hallucinationRate: 'असमर्थित दावा दर',
    nullPreservation: 'शून्य (Null) संरक्षण',
    promptInjectionDefence: 'प्रॉम्प्ट इंजेक्शन सुरक्षा',
    mistakeBreakdown: 'त्रुटि विश्लेषण',
    metricDefinitions: 'मापदंड परिभाषाएँ',
    callPhoneBtn: 'मुझे कॉल करें',
    callPhonePlaceholder: '+919876543210',
    cookiePreferenceTitle: 'सत्र कुकी विकल्प',
    acceptCookieLabel: '8 घंटे की कुकी स्वीकार करें',
    rejectCookieLabel: 'कुकी अस्वीकार करें (केवल टैब)',
    acceptCookieHint: 'HttpOnly कुकी द्वारा 8 घंटे तक सत्र याद रखा जाएगा।',
    rejectCookieHint: 'ब्राउज़र में कोई कुकी सहेजी नहीं जाएगी; पेज रीफ्रेश पर सत्र समाप्त होगा।',
    cookieTabOnlyBadge: 'कुकी अस्वीकृत (केवल टैब)',
    userPasscodeLabel: 'पासकोड',
    userPasscodePlaceholder: 'पासकोड दर्ज करें',
    languageLabel: 'भाषा चुनें',
    dismissWarning: 'चेतावनी बंद करें',
    cookieBannerMsg:
      'हम आपको लॉगिन रखने के लिए केवल एक 8-घंटे की आवश्यक HttpOnly session-id कुकी का उपयोग करते हैं।',
  },
  bn: {
    appName: 'দুর্যোগ সাড়া নিয়ন্ত্রণ মঞ্চ',
    citizenPortal: 'নাগরিক পোর্টাল',
    controlRoom: 'কন্ট্রোল রুম',
    disclaimer:
      'এটি একটি ডিসিশন-সাপোর্ট প্রোটোটাইপ, প্রকৃত জরুরি পরিষেবা নয়। এআই মূল্যায়ন এবং সুপারিশের জন্য মানব যাচাইকরণ আবশ্যক। এই অ্যাপ্লিকেশন জরুরি পরিষেবা ডিসপ্যাচ করে না।',
    signOut: 'সাইন আউট',
    sessionActive: '৮ ঘণ্টার সার্ভার সেশন সক্রিয়',
    userLoginTitle: 'জরুরি সাড়া সাইন ইন',
    userLoginSubtitle:
      'চালিয়ে যেতে আপনার তথ্য দিন। আপনার অনুমোদিত ড্যাশবোর্ড স্বয়ংক্রিয়ভাবে চালু হবে।',
    adminLoginTitle: 'জরুরি সাড়া সাইন ইন',
    adminLoginSubtitle:
      'চালিয়ে যেতে আপনার তথ্য দিন। আপনার অনুমোদিত ড্যাশবোর্ড স্বয়ংক্রিয়ভাবে চালু হবে।',
    identifierLabel: 'ইউজার আইডি বা নাম',
    phoneLabel: 'ফোন নম্বর (ঐচ্ছিক)',
    usernameLabel: 'অপারেটর ইউজারনেম',
    passcodeLabel: 'অপারেটর পাসকোড',
    signInBtn: 'সাইন ইন',
    startVoiceTitle: 'ভয়েস হেল্পলাইন (পূজা)',
    startVoiceDesc:
      'ইংরেজি, হিন্দি, বাংলা, হিংলিশ বা বাংলিশে কথা বলুন। পূজা আপনার তথ্য নিয়ে সংকট সংক্রান্ত প্রশ্ন জিজ্ঞাসা করবে।',
    startVoiceBtn: 'পূজার সাথে কথা বলুন (ভয়েস)',
    textReportTitle: 'টেক্সট ঘটনা রিপোর্ট',
    textReportDesc: 'লিখে জানাতে চান? ইংরেজি, বাংলা, হিন্দি বা মিশ্র ভাষায় রিপোর্ট পাঠান।',
    textReportPlaceholder:
      'কী ঘটেছে, স্থান/ল্যান্ডমার্ক, আক্রান্ত মানুষ, আহত বা প্রয়োজনীয় সাহায্য লিখুন...',
    submitReportBtn: 'রিপোর্ট জমা দিন',
    myReportsTitle: 'আপনার পাঠানো রিপোর্টসমূহ',
    noReportsYet: 'এই সেশনে এখনো কোনো রিপোর্ট জমা হয়নি।',
    overviewTotal: 'মোট ঘটনা',
    overviewCritical: 'সংকটজনক (Critical)',
    overviewHigh: 'উচ্চ অগ্রাধিকার',
    overviewPending: 'যাচাই বাকি',
    overviewConfirmed: 'নিশ্চিতকৃত',
    overviewRejected: 'প্রত্যাখ্যাত',
    priorityQueue: 'অগ্রাধিকার তালিকা',
    verifiedMap: 'যাচাইকৃত মানচিত্র',
    trustPanel: 'বিশ্বাস ও মূল্যায়ন',
    simulateNight: 'সিমুলেট নাইট',
    allPriorities: 'সকল অগ্রাধিকার',
    includeSimulated: 'সিমুলেটেড দেখান',
    searchPlaceholder: 'টিকিট, স্থান, বার্তা খুঁজুন...',
    affected: 'আক্রান্ত',
    injuries: 'আহত',
    confidence: 'আত্মবিশ্বাস',
    reportsCount: 'রিপোর্ট',
    priorityReason: 'অগ্রাধিকারের কারণ',
    originalMessage: 'মূল নাগরিক বার্তা',
    locationEvidence: 'অবস্থানের প্রমাণ',
    suggestedResources: 'প্রস্তাবিত সংস্থান (ডিসপ্যাচ নয়)',
    auditTrail: 'অডিট ইতিহাস',
    priorityHistory: 'অগ্রাধিকার ইতিহাস',
    duplicateLinks: 'ডুপ্লিকেট সম্পর্ক',
    confirmAction: 'নিশ্চিত করুন',
    confirmWithMapAction: 'নিশ্চিত ও মানচিত্র যাচাই',
    editAction: 'সম্পাদনা',
    rejectAction: 'প্রত্যাখ্যান',
    rejectConfirmTitle: 'রিপোর্ট প্রত্যাখ্যান করবেন?',
    rejectConfirmDesc:
      'ঘটনাটি REJECTED হিসেবে চিহ্নিত হবে এবং অডিট লগে সংরক্ষিত থাকবে। কারণ উল্লেখ করুন।',
    rejectReasonLabel: 'প্রত্যাখ্যানের কারণ',
    saveChanges: 'পরিবর্তন সংরক্ষণ',
    cancel: 'বাতিল',
    selectIncidentPrompt:
      'প্রমাণ, প্রস্তাবিত সংস্থান এবং অডিট ইতিহাস দেখতে তালিকা থেকে একটি ঘটনা নির্বাচন করুন।',
    mapRuleNote:
      'সুরক্ষা নীতি: শুধুমাত্র HUMAN_VERIFIED স্থানাঙ্কযুক্ত ঘটনা মানচিত্রে প্রদর্শিত হয়। অযাচাইকৃত অবস্থান দেখানো হয় না।',
    noVerifiedMarkers: 'এখনো কোনো HUMAN_VERIFIED মানচিত্র পিন নেই।',
    simulatedTag: 'সিমুলেটেড',
    evaluationEmpty:
      'এখনো কোনো মূল্যায়ন রান সংরক্ষিত হয়নি। পরিমাপিত ফলাফল দেখতে ধাপ ৯ মূল্যায়ন চালান।',
    simulationHint: 'সিমুলেট নাইট আসল ৫-ধাপের পাইপলাইনের মাধ্যমে সিন্থেটিক দুর্যোগ রিপোর্ট চালায়।',
    startSimulation: 'রিপ্লে শুরু করুন',
    pauseSimulation: 'বিরতি দিন',
    resumeSimulation: 'পুনরায় চালু করুন',
    stepNext: 'পরবর্তী ধাপ',
    resetSimulation: 'সিমুলেশন রিসেট করুন',
    replaySpeed: 'রিপ্লে গতি',
    simulationSummary: 'সিমুলেশন সারসংক্ষেপ',
    runEvaluation: 'পরিমাপিত মূল্যায়ন চালান',
    runningEvaluation: '৫-ধাপের পাইপলাইন মূল্যায়ন চলছে...',
    extractionAccuracy: 'তথ্য উদ্ধার নির্ভুলতা',
    priorityAgreement: 'অগ্রাধিকার সম্মতি',
    locationAccuracy: 'অবস্থান শনাক্তকরণ',
    duplicatePrecision: 'ডুপ্লিকেট নির্ভুলতা',
    hallucinationRate: 'অসমর্থিত দাবির হার',
    nullPreservation: 'নাল (Null) সংরক্ষণ',
    promptInjectionDefence: 'প্রম্পট ইনজেকশন সুরক্ষা',
    mistakeBreakdown: 'ভুলের শ্রেণিবিন্যাস',
    metricDefinitions: 'মেট্রিক সংজ্ঞা',
    callPhoneBtn: 'আমাকে কল করুন',
    callPhonePlaceholder: '+919876543210',
    cookiePreferenceTitle: 'সেশন কুকি পছন্দ',
    acceptCookieLabel: '৮ ঘণ্টার কুকি গ্রহণ করুন',
    rejectCookieLabel: 'কুকি প্রত্যাখ্যান করুন (শুধুমাত্র ট্যাব)',
    acceptCookieHint: 'HttpOnly কুকির মাধ্যমে ৮ ঘণ্টা আপনার সেশন মনে রাখা হবে।',
    rejectCookieHint: 'ব্রাউজারে কোনো কুকি সংরক্ষণ করা হবে না; রিফ্রেশ করলে সেশন শেষ হবে।',
    cookieTabOnlyBadge: 'কুকি প্রত্যাখ্যাত (শুধুমাত্র ট্যাব)',
    userPasscodeLabel: 'পাসকোড',
    userPasscodePlaceholder: 'পাসকোড লিখুন',
    languageLabel: 'ভাষা নির্বাচন করুন',
    dismissWarning: 'সতর্কতা বন্ধ করুন',
    cookieBannerMsg:
      'সেশন মনে রাখতে আমরা শুধুমাত্র একটি প্রয়োজনীয় ৮-ঘণ্টার HttpOnly session-id কুকি ব্যবহার করি।',
  },
} as const;

export type TranslationDict = Record<keyof (typeof TRANSLATIONS)['en'], string>;

interface I18nContextValue {
  lang: UiLanguage;
  setLang: (lang: UiLanguage) => void;
  t: TranslationDict;
}

const I18nContext = createContext<I18nContextValue>({
  lang: 'en',
  setLang: () => undefined,
  t: TRANSLATIONS.en,
});

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [lang, setLangState] = useState<UiLanguage>('en');

  useEffect(() => {
    const saved = window.localStorage.getItem('disaster-ui-lang');
    if (saved === 'en' || saved === 'hi' || saved === 'bn') {
      setLangState(saved);
    }
  }, []);

  const setLang = (next: UiLanguage) => {
    setLangState(next);
    window.localStorage.setItem('disaster-ui-lang', next);
  };

  return React.createElement(
    I18nContext.Provider,
    { value: { lang, setLang, t: TRANSLATIONS[lang] } },
    children
  );
}

export function useI18n(): I18nContextValue {
  return useContext(I18nContext);
}
