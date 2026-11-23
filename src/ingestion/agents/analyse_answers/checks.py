"""Semantic checks and quote verification for answer analysis."""

from ingestion.contracts.brandwide import AnalyseAnswersOutput, AnswerIn


def check_analysis(answers: list[AnswerIn], output: AnalyseAnswersOutput) -> list[str]:
    """Require known answer IDs and gap field keys matching their answers."""
    fields = {answer.answer_id.root: answer.field_key.root for answer in answers}
    errors: list[str] = []
    ids = (
        [item.answer_id.root for item in output.statements]
        + [item.answer_id.root for item in output.claims]
        + [item.answer_id.root for item in output.gaps]
    )
    for answer_id in ids:
        if answer_id not in fields:
            errors.append(f"Unknown answer id: {answer_id}")
    for gap in output.gaps:
        if gap.answer_id.root in fields and gap.field_key.root != fields[gap.answer_id.root]:
            errors.append(f"Field key does not match answer: {gap.answer_id.root}")
    return errors


def verify_quotes(
    answers: list[AnswerIn], output: AnalyseAnswersOutput
) -> tuple[AnalyseAnswersOutput, int]:
    """Drop statements and claims whose quote is absent from their own answer."""
    texts = {answer.answer_id.root: answer.answer_text for answer in answers}
    statements = [
        item
        for item in output.statements
        if item.answer_id.root in texts and item.quote in texts[item.answer_id.root]
    ]
    claims = [
        item
        for item in output.claims
        if item.answer_id.root in texts and item.quote in texts[item.answer_id.root]
    ]
    dropped = len(output.statements) + len(output.claims) - len(statements) - len(claims)
    return AnalyseAnswersOutput(statements=statements, claims=claims, gaps=output.gaps), dropped
