"""
Retrieval evaluation for the FAQ pipeline.

Measures how well the REAL embedding model finds the right FAQ entry, and
helps you choose MAX_DISTANCE (the "not in the FAQ" cutoff).

It does not call the LLM and does not touch your database or Chroma data:
it parses the FAQ, embeds it in memory and compares every golden question
against every FAQ entry.

Usage (from the project root):
    python eval/run_eval.py
    python eval/run_eval.py --faq samples/company_faq.txt --golden eval/golden_set.csv

golden_set.csv columns:
    question  - what a user might type (paraphrases, typos, slang...)
    expected  - the exact FAQ question that should be retrieved, or NONE for
                questions the FAQ cannot answer (these must be rejected)
"""

import argparse
import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.config import settings  # noqa: E402
from utils.embedding import generate_embeddings  # noqa: E402
from utils.faq_parser import extract_text, parse_faq  # noqa: E402


def normalize(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.where(norms == 0, 1, norms)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate FAQ retrieval.")
    parser.add_argument("--faq", default="samples/company_faq.txt")
    parser.add_argument("--golden", default="eval/golden_set.csv")
    args = parser.parse_args()

    items = parse_faq(extract_text(Path(args.faq)))
    if not items:
        sys.exit(f"No FAQ entries could be parsed from {args.faq}")
    questions = [i.question for i in items]

    # Same text the app embeds at upload time.
    embed_texts = [
        f"{i.question}\n{i.answer}" if settings.embed_with_answer else i.question
        for i in items
    ]

    with open(args.golden, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    unknown = {r["expected"] for r in rows if r["expected"] != "NONE"} - set(questions)
    if unknown:
        sys.exit(f"golden_set.csv expects FAQ questions that were not parsed: {sorted(unknown)}")

    faq_vecs = normalize(np.array(generate_embeddings(embed_texts), dtype=float))
    query_vecs = normalize(np.array(generate_embeddings([r["question"] for r in rows]), dtype=float))
    distance = 1 - query_vecs @ faq_vecs.T  # cosine distance, same as Chroma

    in_scope = [k for k, r in enumerate(rows) if r["expected"] != "NONE"]
    out_scope = [k for k, r in enumerate(rows) if r["expected"] == "NONE"]

    # ---- ranking quality (in-scope questions only) ----
    ranks, misses = [], []
    for k in in_scope:
        order = np.argsort(distance[k])
        rank = int(np.where(order == questions.index(rows[k]["expected"]))[0][0]) + 1
        ranks.append(rank)
        if rank > 1:
            misses.append((rows[k]["question"], rows[k]["expected"], questions[order[0]], distance[k][order[0]]))

    ranks_arr = np.array(ranks)
    print(f"\nFAQ entries: {len(items)} | in-scope questions: {len(in_scope)} | out-of-scope: {len(out_scope)}")
    print(f"embed_with_answer={settings.embed_with_answer}  model={settings.embedding_model_name}\n")
    print("RETRIEVAL QUALITY (in-scope questions)")
    print(f"  Hit@1 : {np.mean(ranks_arr <= 1):.1%}")
    print(f"  Hit@3 : {np.mean(ranks_arr <= 3):.1%}")
    print(f"  MRR   : {np.mean(1 / ranks_arr):.3f}")

    # ---- threshold sweep ----
    best_dist = distance.min(axis=1)
    top1_correct = {k: questions[int(np.argmin(distance[k]))] == rows[k]["expected"] for k in in_scope}

    print("\nTHRESHOLD SWEEP  (MAX_DISTANCE: a question is answered only if its best match is within this distance)")
    print("  threshold | answered correctly | wrongly answered | falsely rejected | off-topic rejected | balanced")
    sweep = []
    for t in np.arange(0.20, 1.001, 0.05):
        correct = np.mean([best_dist[k] <= t and top1_correct[k] for k in in_scope])
        wrong = np.mean([best_dist[k] <= t and not top1_correct[k] for k in in_scope])
        false_rej = np.mean([best_dist[k] > t for k in in_scope])
        rejected = np.mean([best_dist[k] > t for k in out_scope]) if out_scope else float("nan")
        balanced = (correct + rejected) / 2 if out_scope else correct
        sweep.append((round(float(t), 2), balanced))
        print(f"  {t:9.2f} | {correct:18.1%} | {wrong:16.1%} | {false_rej:16.1%} | {rejected:18.1%} | {balanced:7.1%}")

    top = max(score for _, score in sweep)
    best_ts = [t for t, score in sweep if score >= top - 1e-9]
    pick = best_ts[len(best_ts) // 2]
    print(f"\nSuggested setting: MAX_DISTANCE={pick}   (balanced score {top:.1%}; best range {best_ts[0]}-{best_ts[-1]})")

    if misses:
        print("\nQUESTIONS WHERE THE RIGHT ENTRY WAS NOT RANKED FIRST")
        for q, expected, got, d in misses:
            print(f"  - '{q}'\n      expected: {expected}\n      got     : {got}  (distance {d:.2f})")

    wrong_rejects = [rows[k]["question"] for k in out_scope if best_dist[k] <= pick]
    if wrong_rejects:
        print(f"\nOFF-TOPIC QUESTIONS THAT STILL GET AN ANSWER AT {pick}:")
        for q in wrong_rejects:
            print(f"  - {q}")


if __name__ == "__main__":
    main()
