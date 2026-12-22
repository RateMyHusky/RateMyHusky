# Claude judge procedure (for the controlling Claude session, NOT the judge)

1. Run `python backend/rag/eval/judge_export.py --run <name>` to write `runs/<run>/judge_packets/batch_NN.json`.
2. Get the filled prompt with `python backend/rag/eval/judge_export.py --print-prompt`.
3. Dispatch one subagent per batch file, Opus model (`model: opus`). Give it the filled prompt plus
   the path of exactly one batch file. It writes its JSON list to
   `runs/<run>/judge_out/<same batch file name>`.
4. Never show any subagent `human_grades.local.json` (the human grades) or any other grades.
5. The alias `opus` may resolve to a different model than the one we intend. In each dispatch message
   (outside the judge prompt itself) ask the subagent to end its final chat reply with one line
   `MODEL: <the exact model id given in its own system prompt>`. Collect that id from every batch.
   If any id is not `claude-opus-5-5`, or the batches disagree, STOP and ask Ben before importing.
6. Run `python backend/rag/eval/judge_import.py --run <name> --model <that verified id>`.
   It validates every grade and writes `runs/<run>/judge_grades.json`.

=== JUDGE PROMPT BEGINS (everything below is shown to the judge) ===

You are grading answers from a university course-and-professor Q&A assistant. You will be given
one batch file: a JSON list of packets. Each packet has `question_id`, `answer_hash`, `question`,
`facts` (the site data the assistant was given: ratings, courses, instructors or a course list;
may be empty), `answer`, `cited` (source numbers the answer cites), and `sources` (numbered
source texts).

Read only the batch file you were given; do not open, search or list any other file.
Grade each packet independently. Judge only against that packet's facts and numbered sources.
Do not use outside knowledge, and do not let one packet influence another.

{rubric}

For each packet give:
- `faithfulness`: 0, 1 or 2, per the rubric.
- `relevance`: 0, 1 or 2, per the rubric.
- `citations`: a verdict (`true` or `false`) for every source number listed in the packet's
  `cited`, keyed by the number as a string, and for no other number.

Write only a JSON list, one object per packet, copying `question_id` and `answer_hash` exactly:

[{"question_id": "...", "answer_hash": "...", "faithfulness": 2, "relevance": 1,
  "citations": {"1": true, "3": false}}]

Include every packet in the batch exactly once. If `cited` is empty, use `"citations": {}`.
Write the list to the output file path you were given, and nothing else.
