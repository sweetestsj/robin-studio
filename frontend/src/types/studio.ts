export type VerticalId = "robin_4cut" | "photo_4cut" | "card_news" | "cinematic";

export type TabId = VerticalId | "archive";

export type FeedbackKind =
  | "text_edit"
  | "swap_photo"
  | "swap_music"
  | "toggle_stylize"
  | "regen_panel"
  | "regen_all"
  | "reset";

export interface SessionVersion {
  id: number;
  session_id: string;
  version: number;
  feedback: string | null;
  feedback_kind: FeedbackKind | null;
  spec: Record<string, unknown>;
  output_s3_key: string | null;
  output_url: string | null;
  media_type: "image/png" | "video/mp4";
  created_at: string;
}

export interface StudioSession {
  id: string;
  vertical: VerticalId;
  prompt: string;
  current_version: number;
  created_at: string;
  latest_output_url: string | null;
  latest_media_type: "image/png" | "video/mp4";
  versions: SessionVersion[];
}

export interface VerticalMeta {
  id: VerticalId;
  label: string;
  emoji: string;
  description: string;
  placeholder: string;
  examplePrompts: string[];
  quickFeedback: string[];
  defaultMediaType: "image/png" | "video/mp4";
}

export const VERTICALS: Record<VerticalId, VerticalMeta> = {
  robin_4cut: {
    id: "robin_4cut",
    label: "로빈툰",
    emoji: "🎨",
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
    defaultMediaType: "image/png",
  },
  photo_4cut: {
    id: "photo_4cut",
    label: "로빈네컷",
    emoji: "📸",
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
    defaultMediaType: "image/png",
  },
  card_news: {
    id: "card_news",
    label: "카드뉴스",
    emoji: "🖼️",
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
    defaultMediaType: "image/png",
  },
  cinematic: {
    id: "cinematic",
    label: "시네마틱",
    emoji: "🎬",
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
    defaultMediaType: "video/mp4",
  },
};

export const FEEDBACK_KIND_LABELS: Record<FeedbackKind, string> = {
  text_edit: "문구 수정",
  swap_photo: "사진 교체",
  swap_music: "음악 교체",
  toggle_stylize: "스타일 전환",
  regen_panel: "컷 부분 재생성",
  regen_all: "전체 재생성",
  reset: "초기화",
};

export type RobinStyleId =
  | "pastel"
  | "instatoon"
  | "ghibli"
  | "crayon"
  | "clay3d"
  | "slamdunk"
  | "hajime";

export interface RobinStyleOption {
  id: RobinStyleId;
  label: string;
  emoji: string;
}

export const ROBIN_4CUT_STYLES: readonly RobinStyleOption[] = [
  { id: "pastel", label: "파스텔 동화", emoji: "🌸" },
  { id: "instatoon", label: "인스타툰", emoji: "✏️" },
  { id: "ghibli", label: "지브리 감성", emoji: "🌿" },
  { id: "crayon", label: "크레파스 일기", emoji: "🖍️" },
  { id: "clay3d", label: "클레이 3D", emoji: "🧸" },
  { id: "slamdunk", label: "슬램덩크", emoji: "🏀" },
  { id: "hajime", label: "더파이팅", emoji: "🥊" },
] as const;

export type PhotoFrameId = "cream" | "black_film" | "pink" | "sky" | "minimal_white";

export interface PhotoFrameOption {
  id: PhotoFrameId;
  emoji: string;
}

export const PHOTO_4CUT_FRAMES: readonly PhotoFrameOption[] = [
  { id: "cream", emoji: "🌸" },
  { id: "black_film", emoji: "🖤" },
  { id: "pink", emoji: "🎀" },
  { id: "sky", emoji: "☁️" },
  { id: "minimal_white", emoji: "🤍" },
] as const;

