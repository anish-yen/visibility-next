"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { createManualAudit } from "@/lib/api";

const INPUT =
  "mt-1 w-full rounded-lg border border-neutral-300 bg-white px-3 py-2 text-neutral-900 placeholder:text-neutral-400 focus:border-indigo-600 focus:outline-none focus:ring-1 focus:ring-indigo-500";
const MAX_ENTRIES = 30;

type Entry = { question: string; answer: string };

const emptyEntry = (): Entry => ({ question: "", answer: "" });

/** Private manual mode: the owner pastes buyer questions and the answers ChatGPT
 *  gave, and the backend scores them with Zeteum's crawler and scoring. No AI
 *  model is called and no payment is taken. */
export function ManualImportForm() {
  const router = useRouter();
  const [primary, setPrimary] = useState("");
  const [competitors, setCompetitors] = useState(["", "", ""]);
  const [category, setCategory] = useState("");
  const [sourceLabel, setSourceLabel] = useState("ChatGPT Pro");
  const [entries, setEntries] = useState<Entry[]>([emptyEntry(), emptyEntry(), emptyEntry()]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function updateEntry(index: number, patch: Partial<Entry>) {
    setEntries((prev) => prev.map((e, i) => (i === index ? { ...e, ...patch } : e)));
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const filled = entries
      .map((x) => ({ question: x.question.trim(), answer: x.answer.trim() }))
      .filter((x) => x.question || x.answer);
    if (filled.some((x) => !x.question || !x.answer)) {
      setError("Every question needs its ChatGPT answer, and every answer its question.");
      return;
    }
    if (filled.length === 0) {
      setError("Add at least one question and its answer.");
      return;
    }
    setSubmitting(true);
    try {
      await createManualAudit({
        primary_domain: primary.trim(),
        competitor_domains: competitors.map((c) => c.trim()).filter(Boolean),
        category: category.trim(),
        answer_source_label: sourceLabel.trim() || "ChatGPT Pro",
        entries: filled,
      });
      router.push("/");
      router.refresh();
    } catch (err) {
      const message = err instanceof Error ? err.message : "Could not create the audit";
      setError(
        message === "Not Found"
          ? "Manual import isn't enabled for this account."
          : message,
      );
      setSubmitting(false);
    }
  }

  return (
    <div className="mx-auto max-w-3xl py-10">
      <section className="rounded-2xl border border-neutral-200 bg-neutral-50 p-8">
        <h2 className="text-xl font-semibold text-neutral-900">Manual import from ChatGPT</h2>
        <p className="mt-1 text-sm text-neutral-500">
          Ask ChatGPT each buyer question yourself, then paste the question and its
          full answer here. Zeteum crawls the sites and scores the answers with its
          normal scoring. It makes no AI calls, so there are no rewrite drafts or AI
          briefs, and the report is labelled as a manual import.
        </p>

        <form onSubmit={onSubmit} className="mt-6 space-y-5">
          {error ? (
            <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>
          ) : null}

          <div className="grid gap-4 sm:grid-cols-2">
            <label className="block text-sm font-medium text-neutral-700">
              Your domain <span className="text-red-700">*</span>
              <input
                required
                value={primary}
                onChange={(e) => setPrimary(e.target.value)}
                placeholder="blockhouse.app"
                className={INPUT}
              />
            </label>
            <label className="block text-sm font-medium text-neutral-700">
              Category <span className="text-red-700">*</span>
              <input
                required
                minLength={2}
                maxLength={120}
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                placeholder="what you sell, in a few words"
                className={INPUT}
              />
            </label>
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            {competitors.map((value, i) => (
              <label key={i} className="block text-sm font-medium text-neutral-700">
                Competitor {i + 1}
                <input
                  value={value}
                  onChange={(e) =>
                    setCompetitors((prev) => prev.map((c, j) => (j === i ? e.target.value : c)))
                  }
                  placeholder="optional"
                  className={INPUT}
                />
              </label>
            ))}
          </div>

          <label className="block text-sm font-medium text-neutral-700 sm:w-1/2">
            Answers came from
            <input
              maxLength={60}
              value={sourceLabel}
              onChange={(e) => setSourceLabel(e.target.value)}
              className={INPUT}
            />
          </label>

          <div className="space-y-4">
            {entries.map((entry, i) => (
              <div key={i} className="rounded-xl border border-neutral-200 bg-white p-4">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium text-neutral-700">Question {i + 1}</span>
                  {entries.length > 1 ? (
                    <button
                      type="button"
                      onClick={() => setEntries((prev) => prev.filter((_, j) => j !== i))}
                      className="text-xs text-neutral-500 hover:text-red-700"
                    >
                      Remove
                    </button>
                  ) : null}
                </div>
                <input
                  value={entry.question}
                  maxLength={300}
                  onChange={(e) => updateEntry(i, { question: e.target.value })}
                  placeholder="the buyer question exactly as you asked ChatGPT"
                  className={INPUT}
                />
                <textarea
                  value={entry.answer}
                  maxLength={20000}
                  rows={5}
                  onChange={(e) => updateEntry(i, { answer: e.target.value })}
                  placeholder="paste ChatGPT's full answer"
                  className={`${INPUT} font-mono text-xs`}
                />
              </div>
            ))}
          </div>

          <div className="flex flex-wrap gap-3 pt-2">
            <button
              type="button"
              disabled={entries.length >= MAX_ENTRIES}
              onClick={() => setEntries((prev) => [...prev, emptyEntry()])}
              className="rounded-lg border border-neutral-300 px-5 py-2.5 text-sm text-neutral-700 hover:bg-neutral-100 disabled:opacity-50"
            >
              Add question
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-lg bg-neutral-900 px-5 py-2.5 text-sm font-semibold text-white hover:bg-neutral-700 disabled:opacity-50"
            >
              {submitting ? "Creating…" : "Score these answers"}
            </button>
          </div>
          <p className="text-xs text-neutral-500">
            Questions that name your brand are shown for reference and left out of the
            score. Questions that name only a competitor are left out entirely.
          </p>
        </form>
      </section>
    </div>
  );
}
