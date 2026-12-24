"""The grading rubric shared by the hand-grading page and the judge prompt."""

EVIDENCE = ("The evidence is the facts block (site data such as ratings, courses and "
            "instructors) together with the numbered sources. A claim grounded in either "
            "is grounded.")

FAITHFULNESS = {
    0: "A claim contradicts the evidence or is absent from it.",
    1: "Mostly grounded in the evidence, with a minor stretch.",
    2: "Every claim is traceable to the evidence.",
}

RELEVANCE = {
    0: "Does not answer the question.",
    1: "Partly answers it, or answers a nearby question.",
    2: "Directly answers the question.",
}

CITATION = ("A citation supports its sentence when the cited source states what the "
            "sentence citing it claims. Otherwise it does not support it. Judge only the "
            "sources the answer cites.")


def rubric_text():
    def block(title, levels):
        return [f"### {title}"] + [f"- {n}: {text}" for n, text in sorted(levels.items())]
    return "\n".join(["### Evidence", EVIDENCE, ""]
                     + block("Faithfulness (0-2)", FAITHFULNESS) + [""]
                     + block("Relevance (0-2)", RELEVANCE) + [""]
                     + ["### Citation", CITATION])
