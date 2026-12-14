import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import {
  ArrowLeft,
  Compass,
  Download,
  LogOut,
  Plus,
  Send,
  Sparkles,
  Trash2,
} from "lucide-react";

import { useAuth } from "../contexts/AuthContext";
import {
  getErrorMessage,
  plannerApi,
  type PlannerConversation,
  type PlannerMapLocation,
  type PlannerMapStop,
  type PlannerBudgetMode,
  type PlannerMessage,
  type PlannerResult,
} from "../lib/api";
import { ItineraryMap } from "../components/planner/ItineraryMap";
import { ThemeToggle } from "../components/ThemeToggle";
import "./PlannerPage.css";

const GUIDANCE = [
  "Starting city and destination",
  "Start date and end date, or trip length in days/nights",
  "Number of travellers",
  "Total budget and currency (bare amounts are treated as INR; foreign currencies use reference rates)",
  "Preferences such as transport, hotel type, pace, must-see activities, or no accommodation needed",
];

function getMapRequest(plan: Record<string, unknown> | null) {
  if (!plan || typeof plan.spec !== "object" || plan.spec === null) return null;
  const spec = plan.spec as Record<string, unknown>;
  if (typeof spec.destination !== "string" || !Array.isArray(plan.itinerary)) return null;

  const places: PlannerMapStop[] = [];
  for (const rawDay of plan.itinerary) {
    if (typeof rawDay !== "object" || rawDay === null || !("day" in rawDay) || !("stops" in rawDay)) {
      continue;
    }
    const day = rawDay.day;
    if (typeof day !== "number" || !Number.isInteger(day) || !Array.isArray(rawDay.stops)) {
      continue;
    }
    for (const rawStop of rawDay.stops) {
      if (
        typeof rawStop === "object"
        && rawStop !== null
        && "name" in rawStop
        && typeof rawStop.name === "string"
        && rawStop.name.trim()
      ) {
        places.push({ day, name: rawStop.name.trim() });
      }
    }
  }
  return places.length
    ? { destination: spec.destination, places: places.slice(0, 12), totalPlaces: places.length }
    : null;
}

function InlineMarkdown({ text }: { text: string }) {
  const displayText = text.replace(
    /\bHotelTier\.(BUDGET|MID|LUXURY)\b/g,
    (_, tier: string) => tier[0] + tier.slice(1).toLowerCase(),
  );
  const parts = displayText.split(
    /(\*\*[^*]+\*\*|\[[^\]]+\]\(https?:\/\/[^)]+\)|https?:\/\/[^\s]+)/g,
  );

  return (
    <>
      {parts.map((part, index) => {
        const link = part.match(/^\[([^\]]+)\]\((https?:\/\/[^)]+)\)$/);
        if (link) {
          return (
            <a key={index} href={link[2]} target="_blank" rel="noreferrer">
              {link[1]}
            </a>
          );
        }
        const bareUrl = part.match(/^(https?:\/\/[^\s]+?)([.,;!?]*)$/);
        if (bareUrl) {
          return (
            <span key={index}>
              <a href={bareUrl[1]} target="_blank" rel="noreferrer">{bareUrl[1]}</a>
              {bareUrl[2]}
            </span>
          );
        }
        if (part.startsWith("**") && part.endsWith("**")) {
          return <strong key={index}>{part.slice(2, -2)}</strong>;
        }
        return part;
      })}
    </>
  );
}

function tableCells(line: string): string[] {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
}

function isTableSeparator(line: string): boolean {
  const cells = tableCells(line);
  return cells.length > 1 && cells.every((cell) => /^:?-{3,}:?$/.test(cell));
}

function MarkdownText({ text }: { text: string }) {
  const lines = text.split(/\r?\n/);
  const blocks: ReactNode[] = [];

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    if (
      line.trim().startsWith("|")
      && index + 1 < lines.length
      && isTableSeparator(lines[index + 1])
    ) {
      const headers = tableCells(line);
      const alignments = tableCells(lines[index + 1]).map(
        (cell): "left" | "center" | "right" =>
          cell.startsWith(":") && cell.endsWith(":")
            ? "center"
            : cell.endsWith(":")
              ? "right"
              : "left",
      );
      const rows: string[][] = [];
      index += 2;
      while (index < lines.length && lines[index].trim().startsWith("|")) {
        rows.push(tableCells(lines[index]));
        index += 1;
      }
      index -= 1;
      const isHotelTable = headers.some((header) => header.toLowerCase() === "tier")
        && headers.some((header) => header.toLowerCase() === "nightly");
      const selectedRows = rows.filter((row) => row[0]?.includes("(selected)"));
      if (isHotelTable && selectedRows.length > 1) {
        rows.forEach((row) => {
          if (row[0]) row[0] = row[0].replace(/\s+\(selected\)$/, "");
        });
      }
      blocks.push(
        <div className="planner-table-wrap" key={`table-${index}`}>
          <table>
            <thead>
              <tr>
                {headers.map((header, columnIndex) => (
                  <th
                    scope="col"
                    key={`${columnIndex}-${header}`}
                    style={{ textAlign: alignments[columnIndex] || "left" }}
                  >
                    <InlineMarkdown text={header} />
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rowIndex) => (
                <tr key={rowIndex}>
                  {headers.map((_, columnIndex) => (
                    <td
                      key={columnIndex}
                      style={{ textAlign: alignments[columnIndex] || "left" }}
                    >
                      <InlineMarkdown text={row[columnIndex] || ""} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }

    const heading = line.match(/^(#{1,6})\s+(.+)$/);
    const bullet = line.match(/^\s*[-*]\s+(.+)$/);
    if (!line.trim()) {
      blocks.push(<div className="planner-markdown-gap" key={index} />);
    } else if (heading) {
      blocks.push(
        <h3 key={index}>
          <InlineMarkdown text={heading[2]} />
        </h3>,
      );
    } else if (bullet) {
      blocks.push(
        <div className="planner-markdown-bullet" key={index}>
          <span aria-hidden="true">•</span>
          <span><InlineMarkdown text={bullet[1]} /></span>
        </div>,
      );
    } else {
      blocks.push(
        <p key={index}>
          <InlineMarkdown text={line} />
        </p>,
      );
    }
  }

  return (
    <div className="planner-markdown">{blocks}</div>
  );
}

function appendMessages(
  current: PlannerMessage[],
  additions: Array<Pick<PlannerMessage, "role" | "content">>,
): PlannerMessage[] {
  const now = new Date().toISOString();
  return [
    ...current,
    ...additions
      .filter((message) => message.content.trim())
      .map((message) => ({
        ...message,
        metadata: {},
        created_at: now,
      })),
  ];
}

export default function PlannerPage() {
  const { isAuthenticated, loading: authLoading, logout } = useAuth();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [query, setQuery] = useState(searchParams.get("q") || "");
  const [conversations, setConversations] = useState<PlannerConversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<PlannerMessage[]>([]);
  const [result, setResult] = useState<PlannerResult | null>(null);
  const [budgetMode, setBudgetMode] = useState<PlannerBudgetMode>("legacy");
  const [revisionChoice, setRevisionChoice] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [busy, setBusy] = useState(false);
  const [researching, setResearching] = useState(false);
  const [error, setError] = useState("");
  const [mapLocations, setMapLocations] = useState<PlannerMapLocation[]>([]);
  const [mapIssue, setMapIssue] = useState<{ notFound: number; lookupErrors: number } | null>(null);
  const [mapError, setMapError] = useState("");
  const [mapLoading, setMapLoading] = useState(false);
  const mapRequest = useMemo(() => getMapRequest(result?.plan || null), [result?.plan]);

  const refreshConversations = useCallback(async () => {
    const { data } = await plannerApi.list();
    setConversations(data);
  }, []);

  useEffect(() => {
    if (!authLoading && isAuthenticated) {
      void refreshConversations().catch((err: unknown) => setError(getErrorMessage(err)));
    }
  }, [authLoading, isAuthenticated, refreshConversations]);

  useEffect(() => {
    if (!mapRequest) {
      setMapLocations([]);
      setMapIssue(null);
      setMapError("");
      setMapLoading(false);
      return;
    }

    let cancelled = false;
    setMapLocations([]);
    setMapIssue(null);
    setMapError("");
    setMapLoading(true);
    plannerApi
      .mapLocations(mapRequest.destination, mapRequest.places)
      .then(({ data }) => {
        if (cancelled) return;
        setMapLocations(data.locations);
        setMapIssue({
          notFound: data.notFound.length,
          lookupErrors: data.lookupErrors.length,
        });
      })
      .catch((err: unknown) => {
        if (!cancelled) setMapError(getErrorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setMapLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [mapRequest]);

  if (authLoading) {
    return <div className="planner-loading" role="status">Loading your planner…</div>;
  }

  if (!isAuthenticated) {
    const pendingQuery = query.trim();
    return (
      <Navigate
        to={pendingQuery ? `/login?q=${encodeURIComponent(pendingQuery)}` : "/login"}
        replace
      />
    );
  }

  const startNewThread = () => {
    setActiveId(null);
    setMessages([]);
    setResult(null);
    setBudgetMode("legacy");
    setFeedback("");
    setRevisionChoice(false);
    setError("");
  };

  const createPlan = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!query.trim() || busy) return;
    setBusy(true);
    setError("");
    setMessages([]);
    setResult(null);
    try {
      const { data } = await plannerApi.createPlan(query.trim(), budgetMode);
      setActiveId(data.conversationId);
      setResult(data);
      setBudgetMode(data.budgetMode);
      setMessages(appendMessages([], [
        { role: "user", content: query.trim() },
        { role: "assistant", content: data.text },
      ]));
      await refreshConversations();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const openConversation = async (conversation: PlannerConversation) => {
    setBusy(true);
    setError("");
    try {
      const { data } = await plannerApi.get(conversation.id);
      setActiveId(conversation.id);
      setMessages(data.messages);
      setResult(data);
      setBudgetMode(data.budgetMode);
      setQuery("");
      setFeedback("");
      setRevisionChoice(false);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const deleteConversation = async () => {
    if (!activeId || busy) return;
    const conversationId = activeId;
    const conversation = conversations.find((item) => item.id === conversationId);
    const title = conversation?.title || "this trip";
    if (!window.confirm(`Permanently remove "${title}" and its conversation history?`)) {
      return;
    }

    setBusy(true);
    setError("");
    try {
      await plannerApi.remove(conversationId);
      setConversations((current) =>
        current.filter((item) => item.id !== conversationId),
      );
      if (activeId === conversationId) {
        setActiveId(null);
        setMessages([]);
        setResult(null);
        setQuery("");
        setFeedback("");
        setRevisionChoice(false);
      }
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const submitApproval = async () => {
    if (!activeId || !result?.awaitingApproval || busy) return;
    const isStartingResearch = result.stage === "confirmation" && !revisionChoice;
    setResearching(isStartingResearch);
    setBusy(true);
    setError("");
    try {
      const { data } = await plannerApi.approval(
        activeId,
        !revisionChoice,
        feedback.trim(),
      );
      setResult(data);
      setMessages((current) => appendMessages(current, [
        {
          role: "user",
          content: result.stage === "confirmation"
            ? revisionChoice
              ? "Trip details not confirmed; I'll update the request."
              : "Confirmed trip details."
            : revisionChoice
              ? `Revise: ${feedback.trim()}`.trim()
              : "Approved the itinerary.",
        },
        { role: "assistant", content: data.text },
      ]));
      setFeedback("");
      setRevisionChoice(false);
      await refreshConversations();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setResearching(false);
      setBusy(false);
    }
  };

  const downloadPdf = async () => {
    if (!activeId || busy) return;
    setBusy(true);
    setError("");
    try {
      const { data, headers } = await plannerApi.pdf(activeId);
      const disposition = headers["content-disposition"] as string | undefined;
      const filename = disposition?.match(/filename="?([^";]+)"?/i)?.[1] || "tripmate-plan.pdf";
      const url = URL.createObjectURL(data);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1_000);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const resultTitle =
    result?.stage === "confirmation"
      ? "Confirm trip details"
      : result?.stage === "draft"
        ? "Draft plan for approval"
      : result?.stage === "clarification"
        ? "A few details needed"
        : "Final travel plan";

  return (
    <main className="planner-shell">
      <header className="planner-toolbar">
        <Link to="/landing" className="planner-brand" aria-label="TripMate home">
          <Compass size={20} strokeWidth={1.7} aria-hidden="true" />
          <span>TripMate<span className="planner-brand-dot">.</span></span>
        </Link>
        <div className="planner-toolbar-actions">
          <ThemeToggle />
          <Link to="/landing" className="planner-toolbar-link">
            <ArrowLeft size={16} aria-hidden="true" />
            Back to home
          </Link>
          <button
            type="button"
            className="planner-toolbar-link"
            onClick={() => {
              logout();
              navigate("/login", { replace: true });
            }}
          >
            <LogOut size={16} aria-hidden="true" />
            Sign out
          </button>
        </div>
      </header>

      <div className="planner-layout">
        <section className="planner-content">
          <div className="planner-page-actions">
            <button type="button" className="planner-new-thread" onClick={startNewThread}>
              <Plus size={16} aria-hidden="true" />
              New thread
            </button>
            <div className="planner-recent-trips">
              <label htmlFor="saved-trip-select">Recent trips</label>
              <select
                id="saved-trip-select"
                value={activeId || ""}
                onChange={(event) => {
                  const conversation = conversations.find((item) => item.id === event.target.value);
                  if (conversation) void openConversation(conversation);
                }}
                disabled={busy || conversations.length === 0}
                aria-label="Open a recent trip"
              >
                <option value="">
                  {conversations.length ? "Choose a saved trip" : "No saved trips"}
                </option>
                {conversations.map((conversation) => (
                  <option value={conversation.id} key={conversation.id}>
                    {conversation.title || "New trip"}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="planner-delete-trip"
                onClick={() => void deleteConversation()}
                disabled={busy || !activeId}
                aria-label="Delete selected trip from history"
                title="Delete selected trip"
              >
                <Trash2 size={15} aria-hidden="true" />
              </button>
            </div>
          </div>
          <div className="planner-eyebrow"><Sparkles size={13} aria-hidden="true" /> AI TRAVEL PLANNER</div>
          <h1 className="planner-title">Plan your next trip with TripMate</h1>
          <p className="planner-subtitle">
            Describe your trip and preferences. TripMate will summarize the details for your confirmation
            before its specialist agents research flights, stays, weather, and activities.
          </p>

          <form className="planner-card planner-request" onSubmit={createPlan}>
            <label htmlFor="travel-request" className="planner-card-title">Travel request</label>
            <textarea
              id="travel-request"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Plan a 7-day trip from Delhi to Jaipur for 2 people, budget 15000 INR. I prefer budget hotels and no overnight flights."
              rows={4}
              disabled={busy}
            />
            <fieldset className="planner-budget-mode" disabled={busy}>
              <legend>Budget calculation</legend>
              <label>
                <input
                  type="radio"
                  name="budget-mode"
                  value="legacy"
                  checked={budgetMode === "legacy"}
                  onChange={() => setBudgetMode("legacy")}
                />
                Current budget
                <span>Existing calculation</span>
              </label>
              <label>
                <input
                  type="radio"
                  name="budget-mode"
                  value="modular"
                  checked={budgetMode === "modular"}
                  onChange={() => setBudgetMode("modular")}
                />
                Enhanced budget
                <span>10% contingency and cheaper researched suggestions</span>
              </label>
            </fieldset>
            <div className="planner-guidance" role="note">
              <strong>For a better plan, include:</strong>
              <ul>
                {GUIDANCE.map((item) => <li key={item}>{item}</li>)}
              </ul>
              <p>If dates or trip length are missing, TripMate will ask instead of guessing.</p>
            </div>
            {error && <div className="planner-error" role="alert">{error}</div>}
            <div className="planner-request-actions">
              <span>Research is source-grounded; unverified prices are left out.</span>
              <button type="submit" className="planner-primary-button" disabled={busy || !query.trim()}>
                <Send size={15} aria-hidden="true" />
                {busy ? "Agents are planning…" : "Create plan"}
              </button>
            </div>
          </form>

          {result && (
            <section className="planner-card planner-result" aria-live="polite">
              <div className="planner-result-heading">
                <h2>{resultTitle}</h2>
                {result.plan && (
                  <button
                    type="button"
                    className="planner-secondary-button"
                    onClick={() => void downloadPdf()}
                    disabled={busy}
                  >
                    <Download size={15} aria-hidden="true" />
                    Download PDF
                  </button>
                )}
              </div>
              {result.text ? (
                <MarkdownText text={result.text} />
              ) : (
                <p className="planner-muted">No plan details are available for this thread yet.</p>
              )}
              {result.accommodation?.bookingStatus === "booked" && (
                <div className="planner-accommodation-status" role="status">
                  <strong>Accommodation reported as booked</strong>
                  <p>
                    Hotel research was skipped. TripMate has not independently verified
                    the booking.
                  </p>
                  {result.accommodation.priceStatus === "user_reported_unverified" && (
                    <p>
                      User-reported price: {result.accommodation.reportedPrice || "provided"}
                      {result.accommodation.priceInr !== null
                        ? " (included in the partial budget, unverified)."
                        : " (not converted or included in the INR budget)."}
                    </p>
                  )}
                  {result.accommodation.priceStatus === "unknown" && (
                    <p>
                      Accommodation cost is unknown and excluded from the total; the
                      budget remains incomplete.
                    </p>
                  )}
                </div>
              )}
              {result.accommodation?.bookingStatus === "not_needed" && (
                <div className="planner-accommodation-status" role="status">
                  <strong>Accommodation not needed</strong>
                  <p>
                    Hotel research was skipped as requested. No accommodation cost is
                    included in the budget.
                  </p>
                </div>
              )}
              {(result.accommodation?.bookingStatus === "partial"
                || result.accommodation?.bookingStatus === "ambiguous") && (
                <div className="planner-accommodation-status" role="status">
                  Accommodation details need clarification; research has not started.
                </div>
              )}
              {result.budgetStatus === "incomplete" && (
                <div className="planner-budget-incomplete" role="status">
                  Budget incomplete: one or more costs are unknown or unverified.
                  The shown subtotal is not a confirmed total.
                </div>
              )}
              {mapLoading && (
                <div className="planner-map-loading" role="status">Locating itinerary stops for the map…</div>
              )}
              {mapError && (
                <p className="planner-map-error" role="status">
                  The map could not be loaded: {mapError}
                </p>
              )}
              {!mapLoading && mapLocations.length > 0 && (
                <ItineraryMap
                  locations={mapLocations}
                  totalStops={mapRequest?.totalPlaces || mapLocations.length}
                  notFoundCount={mapIssue?.notFound || 0}
                  lookupErrorCount={mapIssue?.lookupErrors || 0}
                />
              )}
              {!mapLoading && !mapError && mapRequest && mapLocations.length === 0 && (
                <p className="planner-map-error" role="status">
                  {mapIssue?.lookupErrors
                    ? `The map provider could not provide locations for ${mapIssue.lookupErrors} of ${mapRequest.totalPlaces} itinerary stops.`
                    : mapIssue?.notFound
                      ? `The map provider could not find any of these ${mapIssue.notFound} itinerary stops.`
                      : "No itinerary locations could be mapped for this plan."}
                </p>
              )}
            </section>
          )}

          {result?.awaitingApproval && (
            <section className="planner-card planner-approval">
              <h2>
                {result.stage === "confirmation"
                  ? "Confirm the request before planning"
                  : "Approve or request changes"}
              </h2>
              <fieldset disabled={busy}>
                <legend>
                  {result.stage === "confirmation"
                    ? "Are these trip details correct?"
                    : "Do you approve this plan?"}
                </legend>
                <label>
                  <input
                    type="radio"
                    name="approval"
                    checked={!revisionChoice}
                    onChange={() => setRevisionChoice(false)}
                  />
                  {result.stage === "confirmation" ? "Yes, start planning" : "Yes"}
                </label>
                <label>
                  <input
                    type="radio"
                    name="approval"
                    checked={revisionChoice}
                    onChange={() => setRevisionChoice(true)}
                  />
                  {result.stage === "confirmation"
                    ? "No, I need to update the request"
                    : "No, revise the plan"}
                </label>
              </fieldset>
              {result.stage !== "confirmation" && (
                <>
                  <label className="planner-feedback-label" htmlFor="revision-feedback">
                    What should change?
                  </label>
                  <textarea
                    id="revision-feedback"
                    value={feedback}
                    onChange={(event) => setFeedback(event.target.value)}
                    disabled={busy || !revisionChoice}
                    placeholder="e.g. use the budget hotel, switch to the train, remove Amber Fort"
                    rows={3}
                  />
                </>
              )}
              <button
                type="button"
                className="planner-primary-button"
                onClick={() => void submitApproval()}
                disabled={
                  busy
                  || (result.stage !== "confirmation" && revisionChoice && !feedback.trim())
                }
              >
                {busy
                  ? researching
                    ? "Agents are researching…"
                    : result.stage === "confirmation"
                      ? revisionChoice
                        ? "Updating request…"
                        : "Confirming…"
                      : "Updating the plan…"
                  : result.stage === "confirmation"
                    ? revisionChoice
                      ? "Cancel and edit the request"
                      : "Confirm and start planning"
                    : "Submit approval"}
              </button>
              {researching && (
                <div className="planner-agent-progress" role="status" aria-live="polite">
                    <span className="planner-progress-spinner" aria-hidden="true" />
                    <div>
                      <strong>Your travel agents are working</strong>
                      <p>
                        {result.accommodation?.bookingStatus === "booked"
                          ? "TripMate is researching transport, weather, and activities. Hotel research is skipped because you reported accommodation as booked."
                          : result.accommodation?.bookingStatus === "not_needed"
                            ? "TripMate is researching transport, weather, and activities. Hotel research is skipped because you said accommodation is not needed."
                            : "TripMate is researching transport, stays, weather, and activities."}
                        {" "}This may take a few minutes. Your plan will appear here when the research is complete.
                      </p>
                    </div>
                </div>
              )}
            </section>
          )}

          {activeId && messages.length > 0 && (
            <details className="planner-history">
              <summary>Conversation history</summary>
              <div className="planner-history-content">
                {messages.map((message, index) => (
                  <article className="planner-history-message" key={`${message.created_at}-${index}`}>
                    <strong>{message.role === "user" ? "You" : "TripMate"}</strong>
                    <MarkdownText text={message.content} />
                  </article>
                ))}
              </div>
            </details>
          )}
        </section>
      </div>
    </main>
  );
}
