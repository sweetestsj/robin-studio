import type { FeedbackKind, PhotoFrameId, RobinStyleId, TabId, VerticalId } from "./types/studio";

export type Lang = "ko" | "en";

const STORAGE_KEY = "robin-studio-lang";

export function loadSavedLang(): Lang {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (raw === "en" || raw === "ko") return raw;
  } catch {
    // Ignore storage errors (private browsing, SSR)
  }
  return "ko";
}

export function saveLang(lang: Lang): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, lang);
  } catch {
    // Ignore storage errors
  }
}

export interface VerticalCopy {
  label: string;
  description: string;
  placeholder: string;
  examplePrompts: string[];
  quickFeedback: string[];
}

export interface UiStrings {
  brand: string;
  mainNavAria: string;
  tabs: Record<TabId, string>;
  verticals: Record<VerticalId, VerticalCopy>;
  styles: Record<RobinStyleId, string>;
  feedbackKinds: Record<FeedbackKind, string>;
  styleLabel: string;
  styleAria: string;
  promptLabel: string;
  examplePromptsAria: string;
  generateIdle: string;
  generateBusy: string;
  versionHistoryAria: string;
  draftReadySuffix: string;
  appliedRequestPrefix: string;
  saveBtn: string;
  savingBtn: string;
  shareBtn: string;
  sharingBtn: string;
  resetBtn: string;
  feedbackLabel: string;
  quickFeedbackAria: string;
  feedbackPlaceholder: string;
  feedbackSubmitIdle: string;
  feedbackSubmitBusy: string;
  noticeResetFeedback: string;
  noticeResetDone: string;
  noticeSaved: (filename: string) => string;
  noticeShared: string;
  noticeCopied: string;
  noticeShareFallbackDownload: (filename: string) => string;
  errGenerate: string;
  errFeedback: string;
  errReset: string;
  errSave: string;
  errShare: string;
  archiveTitle: string;
  archiveSubtitle: string;
  archiveRefresh: string;
  archiveFilterAria: string;
  archiveFilterAll: string;
  archiveLoading: string;
  archiveEmptyTitle: string;
  archiveEmptySub: string;
  archiveLoadErr: string;
  gateTitle: string;
  gateSubtitle: string;
  gatePlaceholder: string;
  gateSubmit: string;
  gateSubmitting: string;
  gateError: string;
  logoutBtn: string;
  progressStages: Record<VerticalId, readonly string[]>;
  progressFeedback: readonly string[];
  autoFillBtn: string;
  frames: Record<PhotoFrameId, string>;
  frameLabel: string;
  frameAria: string;
  slotSwapLabel: string;
  slotSwapBtn: (slot: number) => string;
}

export const UI_STRINGS: Record<Lang, UiStrings> = {
  ko: {
    brand: "로빈스튜디오",
    mainNavAria: "메인 메뉴",
    tabs: {
      robin_4cut: "로빈툰",
      photo_4cut: "로빈네컷",
      card_news: "카드뉴스",
      cinematic: "시네마틱",
      archive: "보관함",
    },
    verticals: {
      robin_4cut: {
        label: "로빈툰",
        description: "다양한 그림 스타일의 4컷 만화로 로빈이의 하루를 기록해요",
        placeholder: "예: 로빈이는 먹는거를 좋아해",
        examplePrompts: [
          "로빈이는 먹는거를 좋아해",
          "공원에서 비눗방울 쫓아다니며 신난 하루",
          "아침에 늦잠 자고 딸기 먹으며 웃는 로빈이",
        ],
        quickFeedback: [
          "사진은 그대로, 만화만 다시",
          "다른 사진으로 바꿔줘",
          "1번 컷 문구 수정해줘",
          "1×4 세로로 바꿔줘",
          "3번 컷 다시 그려줘",
        ],
      },
      photo_4cut: {
        label: "로빈네컷",
        description: "주제에 딱 맞는 로빈이 실사 베스트 4장을 인생네컷으로 골라드려요",
        placeholder: "예: 환하게 웃는 로빈이 모음",
        examplePrompts: [
          "환하게 웃는 로빈이 모음",
          "로빈이는 먹는거를 좋아해",
          "엄마 아빠랑 함께한 행복한 순간",
        ],
        quickFeedback: [
          "블랙 필름으로 바꿔줘",
          "핑크 부스로 바꿔줘",
          "스카이 블루로 바꿔줘",
          "전체 사진 교체해줘",
          "제목 문구 수정해줘",
        ],
      },
      card_news: {
        label: "카드뉴스",
        description: "보관함 사진으로 감성적인 한 장 카드뉴스를 만들어요",
        placeholder: "예: 로빈이가 오늘 하루 응원해요",
        examplePrompts: [
          "로빈이가 오늘 하루 응원해요",
          "벚꽃 아래서 환하게 웃는 로빈이",
          "할머니 댁에서 수박 먹으며 함박웃음 지은 여름날",
        ],
        quickFeedback: [
          "제목 문구 수정해줘",
          "다른 사진으로 바꿔줘",
          "일러스트 스타일로 토글해줘",
        ],
      },
      cinematic: {
        label: "시네마틱",
        description: "테마에 맞는 사진 5~7장으로 10~15초 감성 릴스를 만들어요",
        placeholder: "예: 로빈이의 첫 바닷가 여행 하이라이트, 잔잔하고 따뜻한 느낌",
        examplePrompts: [
          "봄 소풍 베스트 컷 모음, 밝고 경쾌하게",
          "잠들기 전 포근한 하루 마무리 릴스",
        ],
        quickFeedback: [
          "타이틀 문구 바꿔줘",
          "배경음악 더 잔잔하게 바꿔줘",
          "사진 몇 장 교체해줘",
        ],
      },
    },
    styles: {
      pastel: "파스텔 동화",
      instatoon: "인스타툰",
      ghibli: "지브리 감성",
      crayon: "크레파스 일기",
      clay3d: "클레이 3D",
      slamdunk: "슬램덩크",
      hajime: "더파이팅",
    },
    feedbackKinds: {
      text_edit: "문구 수정",
      swap_photo: "사진 교체",
      swap_music: "음악 교체",
      toggle_stylize: "스타일 전환",
      regen_panel: "컷 부분 재생성",
      regen_all: "전체 재생성",
      reset: "초기화",
    },
    styleLabel: "그림 스타일",
    styleAria: "그림 스타일 선택",
    promptLabel: "어떤 추억을 만들어 볼까요?",
    examplePromptsAria: "예시 프롬프트",
    generateIdle: "초안 만들기",
    generateBusy: "초안 만드는 중...",
    versionHistoryAria: "버전 히스토리",
    draftReadySuffix: "초안이 준비되었어요",
    appliedRequestPrefix: "반영된 요청:",
    saveBtn: "저장",
    savingBtn: "저장 중...",
    shareBtn: "공유",
    sharingBtn: "공유 중...",
    resetBtn: "초기화",
    feedbackLabel: "수정하고 싶은 부분을 알려주세요",
    quickFeedbackAria: "빠른 수정 제안",
    feedbackPlaceholder: "예: 2번 컷 문구를 '까르르 웃었어요'로 바꿔줘",
    feedbackSubmitIdle: "수정",
    feedbackSubmitBusy: "적용 중...",
    noticeResetFeedback: "초기화했어요. 새로운 아이디어를 입력해 보세요!",
    noticeResetDone: "초기화했어요. 처음부터 새로 만들 수 있어요.",
    noticeSaved: (filename) => `다운로드 폴더에 "${filename}" 저장을 시작했어요!`,
    noticeShared: "공유 시트를 열었어요.",
    noticeCopied: "이미지를 클립보드에 복사했어요! 카카오톡·메신저에 바로 붙여넣기(⌘V) 할 수 있어요.",
    noticeShareFallbackDownload: (filename) =>
      `현재 브라우저에서 바로 공유가 지원되지 않아 다운로드 폴더에 "${filename}"로 저장했어요.`,
    errGenerate: "초안 생성 중 오류가 발생했어요.",
    errFeedback: "수정 요청 중 오류가 발생했어요.",
    errReset: "초기화 중 오류가 발생했어요.",
    errSave: "파일 저장 중 오류가 발생했어요.",
    errShare: "공유 중 오류가 발생했어요.",
    archiveTitle: "보관함",
    archiveSubtitle: "우리 가족이 함께 만든 추억들을 모아봐요",
    archiveRefresh: "새로고침",
    archiveFilterAria: "보관함 필터",
    archiveFilterAll: "전체",
    archiveLoading: "보관함을 불러오는 중이에요...",
    archiveEmptyTitle: "아직 저장된 작품이 없어요 🐣",
    archiveEmptySub: "로빈네컷, 카드뉴스, 시네마틱 탭에서 첫 추억을 만들어 보세요!",
    archiveLoadErr: "보관함을 불러오지 못했어요.",
    gateTitle: "가족 전용 공간이에요 🔒",
    gateSubtitle: "로빈이 추억을 안전하게 지키기 위해 가족 암호를 입력해 주세요.",
    gatePlaceholder: "가족 암호 입력",
    gateSubmit: "입장하기",
    gateSubmitting: "확인 중...",
    gateError: "암호가 일치하지 않아요. 다시 확인해 주세요.",
    logoutBtn: "잠금",
    progressStages: {
      robin_4cut: [
        "보관함에서 스토리에 어울리는 로빈이 사진을 찾고 있어요",
        "재미있는 4컷 스토리와 대사를 구상하고 있어요",
        "선택한 스타일로 4컷 만화를 정성껏 그리고 있어요",
        "로빈이 사진과 손글씨 자막을 깔끔하게 마무리하고 있어요",
      ],
      photo_4cut: [
        "보관함에서 주제에 딱 맞는 로빈이 사진을 찾고 있어요",
        "표정과 구도가 가장 예쁜 베스트 4장을 고르고 있어요",
        "인생네컷 프레임으로 깔끔하게 완성하고 있어요",
      ],
      card_news: [
        "주제에 딱 맞는 로빈이 사진을 고르고 있어요",
        "사진에 어울리는 감성 문구를 쓰고 있어요",
        "깔끔한 카드뉴스로 마무리하고 있어요",
      ],
      cinematic: [
        "테마에 맞는 베스트 사진 5장을 고르고 있어요",
        "분위기에 어울리는 배경음악을 매칭하고 있어요",
        "부드러운 전환과 줌 효과로 영상을 만들고 있어요",
      ],
    },
    progressFeedback: [
      "요청하신 수정 사항을 확인하고 있어요",
      "새로운 버전을 정성껏 적용하고 있어요",
      "완성된 결과물을 깔끔하게 조립하고 있어요",
    ],
    autoFillBtn: "추천 입력",
    frames: {
      cream: "파스텔 크림",
      black_film: "블랙 필름",
      pink: "핑크 부스",
      sky: "스카이 블루",
      minimal_white: "미니멀 화이트",
    },
    frameLabel: "프레임 스타일",
    frameAria: "인생네컷 프레임 선택",
    slotSwapLabel: "사진 개별 교체 (무료)",
    slotSwapBtn: (slot) => `${slot}번 교체`,
  },
  en: {
    brand: "Robin Studio",
    mainNavAria: "Main navigation",
    tabs: {
      robin_4cut: "Toon",
      photo_4cut: "4-Cut",
      card_news: "Card",
      cinematic: "Reel",
      archive: "Archive",
    },
    verticals: {
      robin_4cut: {
        label: "Robin Toon",
        description: "Turn Robin's moments into a 4-panel family comic in your favorite art style",
        placeholder: "e.g., Robin loves eating yummy food",
        examplePrompts: [
          "Robin loves eating yummy food",
          "Robin chasing soap bubbles at the sunny park",
          "Sleepy Robin waking up and laughing over strawberries",
        ],
        quickFeedback: [
          "Keep photo, redo comic",
          "Swap with another photo",
          "Edit panel 1 caption",
          "Switch to 1×4 vertical",
          "Redraw panel 3",
        ],
      },
      photo_4cut: {
        label: "Robin 4-Cut",
        description: "Curate the 4 best real Robin photos for your theme in a classic photo-booth frame",
        placeholder: "e.g., Robin's brightest smiles",
        examplePrompts: [
          "Robin's brightest smiles",
          "Robin loves eating yummy food",
          "Happy moments with Mom and Dad",
        ],
        quickFeedback: [
          "Switch to Black Film",
          "Switch to Pink Booth",
          "Switch to Sky Blue",
          "Swap all photos",
          "Edit title text",
        ],
      },
      card_news: {
        label: "Card News",
        description: "Create a heartwarming editorial photo card from your Vault",
        placeholder: "e.g., Robin is cheering you on today",
        examplePrompts: [
          "Robin is cheering you on today",
          "Robin smiling brightly under cherry blossoms",
          "Summer day eating watermelon with a giant smile",
        ],
        quickFeedback: [
          "Edit title text",
          "Swap photo",
          "Toggle illustration style",
        ],
      },
      cinematic: {
        label: "Cinematic",
        description: "Stitch 5–7 Vault photos into a 10–15s highlight reel with music",
        placeholder: "e.g., Robin's first beach trip highlights, warm and cozy vibe",
        examplePrompts: [
          "Spring picnic best moments, upbeat and bright",
          "Cozy bedtime wind-down highlight reel",
        ],
        quickFeedback: [
          "Change title text",
          "Use calmer background music",
          "Swap a few photos",
        ],
      },
    },
    styles: {
      pastel: "Pastel Storybook",
      instatoon: "Instatoon",
      ghibli: "Ghibli Vibe",
      crayon: "Crayon Diary",
      clay3d: "Clay 3D",
      slamdunk: "Slam Dunk",
      hajime: "Hajime no Ippo",
    },
    feedbackKinds: {
      text_edit: "Text Edit",
      swap_photo: "Photo Swap",
      swap_music: "Music Swap",
      toggle_stylize: "Style Switch",
      regen_panel: "Panel Redraw",
      regen_all: "Full Regen",
      reset: "Reset",
    },
    styleLabel: "Art Style",
    styleAria: "Choose art style",
    promptLabel: "What memory should we create?",
    examplePromptsAria: "Example prompts",
    generateIdle: "Create Draft",
    generateBusy: "Creating draft...",
    versionHistoryAria: "Version history",
    draftReadySuffix: "draft is ready",
    appliedRequestPrefix: "Applied feedback:",
    saveBtn: "Save",
    savingBtn: "Saving...",
    shareBtn: "Share",
    sharingBtn: "Sharing...",
    resetBtn: "Reset",
    feedbackLabel: "Tell me what you'd like to tweak",
    quickFeedbackAria: "Quick feedback suggestions",
    feedbackPlaceholder: "e.g., Change panel 2 caption to 'Best day ever!'",
    feedbackSubmitIdle: "Apply",
    feedbackSubmitBusy: "Applying...",
    noticeResetFeedback: "Reset complete. Enter a fresh idea!",
    noticeResetDone: "Session reset. Ready to start fresh!",
    noticeSaved: (filename) => `Downloading "${filename}" to your Downloads folder!`,
    noticeShared: "Opened the share sheet.",
    noticeCopied: "Image copied to clipboard! Paste (⌘V) directly into Messages, Slack, or KakaoTalk.",
    noticeShareFallbackDownload: (filename) =>
      `Direct file sharing isn't supported in this browser, so "${filename}" was saved to Downloads.`,
    errGenerate: "Failed to generate draft.",
    errFeedback: "Failed to apply feedback.",
    errReset: "Failed to reset session.",
    errSave: "Failed to save file.",
    errShare: "Failed to share file.",
    archiveTitle: "Archive",
    archiveSubtitle: "All the family memories created together",
    archiveRefresh: "Refresh",
    archiveFilterAria: "Archive filter",
    archiveFilterAll: "All",
    archiveLoading: "Loading archive...",
    archiveEmptyTitle: "No saved creations yet 🐣",
    archiveEmptySub: "Create your first memory in 4-Cut, Card News, or Cinematic!",
    archiveLoadErr: "Failed to load archive.",
    gateTitle: "Family-Only Space 🔒",
    gateSubtitle: "Enter the family passcode to keep Robin's memories private.",
    gatePlaceholder: "Enter family passcode",
    gateSubmit: "Enter Studio",
    gateSubmitting: "Checking...",
    gateError: "Incorrect passcode. Please try again.",
    logoutBtn: "Lock",
    progressStages: {
      robin_4cut: [
        "Finding matching Robin photos in your Vault",
        "Writing a tight 4-panel story & captions",
        "Illustrating the comic panels in your chosen style",
        "Compositing Robin's photo & captions together",
      ],
      photo_4cut: [
        "Finding matching Robin photos in your Vault",
        "Curating the 4 best distinct shots for your theme",
        "Framing your 2×2 photo-booth print",
      ],
      card_news: [
        "Picking the best-matching Robin photo from your Vault",
        "Writing heartwarming copy for the photo",
        "Compositing your 1080×1350 photo card",
      ],
      cinematic: [
        "Selecting the best 5 matching photos from your Vault",
        "Matching a cozy soundtrack to the mood",
        "Rendering smooth Ken Burns & crossfade video",
      ],
    },
    progressFeedback: [
      "Analyzing your requested tweak",
      "Applying changes to create the new version",
      "Finishing and compositing the updated result",
    ],
    autoFillBtn: "Auto-fill",
    frames: {
      cream: "Pastel Cream",
      black_film: "Black Film",
      pink: "Pink Booth",
      sky: "Sky Blue",
      minimal_white: "Minimal White",
    },
    frameLabel: "Frame Style",
    frameAria: "Choose photo booth frame",
    slotSwapLabel: "Swap individual photo ($0)",
    slotSwapBtn: (slot) => `Swap #${slot}`,
  },
};
