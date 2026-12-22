"""The grading rubric shared by the hand-grading page and the judge prompt."""

FAITHFULNESS = {
    0: "A claim contradicts the sources or is absent from them.",
    1: "Mostly grounded in the sources, with a minor stretch.",
    2: "Every claim is traceable to a source.",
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
    return "\n".join(block("Faithfulness (0-2)", FAITHFULNESS) + [""]
                     + block("Relevance (0-2)", RELEVANCE) + [""]
                     + ["### Citation", CITATION])
