export interface User {
  id: string;
  name: string;
  email: string;
  picture?: string;
}

export type TripStatus = "draft" | "planned" | "completed";

export interface Trip {
  id: string;
  title: string;
  destination?: string;
  startDate?: string;
  endDate?: string;
  status?: TripStatus;
  coverImage?: string;
  createdAt?: string;
}

export interface Conversation {
  id: string;
  title: string;
  tripId?: string;
  updatedAt?: string;
}

export interface ToolActivity {
  id: string;
  name: string;
  status: "running" | "done" | "error";
  detail?: string;
}

export interface ItineraryDay {
  day: number | string;
  title?: string;
  items?: string[];
}

export interface ItineraryData {
  title?: string;
  destination?: string;
  days?: ItineraryDay[];
}

export interface HotelCardData {
  id?: string;
  name: string;
  rating?: number;
  price?: string | number;
  image?: string;
  location?: string;
}

export interface PlaceCardData {
  id: string;
  name: string;
  description?: string;
  image?: string;
  category?: string;
}

export interface BudgetItem {
  label: string;
  amount: string | number;
}

export interface TransportRow {
  mode: string;
  from: string;
  to: string;
  duration?: string;
  price?: string;
}

export interface ApprovalWidgetData {
  threadId?: string;
  question?: string;
  draft?: string;
}

export type ChatWidget =
  | { type: "hotel_cards"; data: HotelCardData[] }
  | { type: "place_cards"; data: PlaceCardData[] }
  | { type: "itinerary"; data: ItineraryData }
  | { type: "budget"; data: { items: BudgetItem[]; total?: string | number } }
  | { type: "transport_table"; data: TransportRow[] }
  | { type: "question"; data: QuestionCardData }
  | { type: "approval"; data: ApprovalWidgetData };

export type ChatMessage =
  | { kind: "user"; id: string; text: string }
  | {
      kind: "assistant";
      id: string;
      text: string;
      widgets?: ChatWidget[];
      toolActivities?: ToolActivity[];
      error?: boolean;
    }
  | { kind: "answered"; id: string; question: string; answerLabel: string };

export interface QuestionOption {
  id: string;
  label: string;
  description?: string;
}

export interface Question {
  id: string;
  prompt: string;
  options: QuestionOption[];
}

export interface QuestionCardData {
  questions: Question[];
}

export interface SavedPlace {
  id: string;
  name: string;
  image?: string;
}
