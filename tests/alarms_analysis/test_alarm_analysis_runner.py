from unittest.mock import patch
import httpx, ollama, pytest
from pydantic import ValidationError
from api_integrations.alarms_analysis.evals.runner import (
    analyze_evaluation_case_result,
    evaluate_analysis_stats,
)

from api_integrations.alarms_analysis.models import (
    AlarmNoteAnalysis,
    AlarmAnalysisResult,
    EvaluationCaseResult,
)


def test_analyze_evaluation_case_result(valid_analysis_result, valid_golden_case):
    with patch(
        "api_integrations.alarms_analysis.evals.runner.analyze_alarm_note"
    ) as mock_analysis:
        mock_analysis.return_value = valid_analysis_result
        result = analyze_evaluation_case_result(valid_golden_case)
        assert result.id == valid_golden_case.id
        assert result.actual == valid_analysis_result
        assert result.error_type is None
        mock_analysis.assert_called_once_with(valid_golden_case.note)


def make_validation_error(raw_json: str) -> ValidationError:
    with pytest.raises(ValidationError) as exc_info:
        AlarmNoteAnalysis.model_validate_json(raw_json)

    return exc_info.value


invalid_json_error = make_validation_error("json_invalid")
invalid_schema_error = make_validation_error("{}")


@pytest.mark.parametrize(
    "side_effect,error_type,error_message",
    [
        (httpx.ReadTimeout("Timeout reached"), "timeout", "Timeout reached"),
        (
            ollama.ResponseError("Model error"),
            "model_error",
            "Model error (status code: -1)",
        ),
        (invalid_json_error, "invalid_json", str(invalid_json_error)),
        (invalid_schema_error, "invalid_schema", str(invalid_schema_error)),
        (ConnectionError("Connection refused"), "connection", "Connection refused"),
        (
            ValueError("Invalid evidence"),
            "invalid_evidence",
            "Invalid evidence",
        ),
    ],
)
def test_analyze_evaluation_case_handles_errors(
    side_effect, error_type, error_message, valid_golden_case
):
    with patch(
        "api_integrations.alarms_analysis.evals.runner.analyze_alarm_note"
    ) as mock_analysis:
        mock_analysis.side_effect = side_effect
        result = analyze_evaluation_case_result(valid_golden_case)
        assert result.actual is None
        assert result.error_type == error_type
        assert result.error_message == error_message
        mock_analysis.assert_called_once_with(valid_golden_case.note)


def test_evaluate_analysis_stats():
    expected = AlarmAnalysisResult(
        category="electrical",
        priority="high",
        requires_review=False,
    )

    cases = [
        # Wszystkie pola poprawne
        EvaluationCaseResult(
            id="PLC_01",
            expected=expected,
            actual=expected,
        ),
        # Niepoprawna kategoria
        EvaluationCaseResult(
            id="PLC_02",
            expected=expected,
            actual=AlarmAnalysisResult(
                category="mechanical",
                priority="high",
                requires_review=False,
            ),
        ),
        # Timeout modelu
        EvaluationCaseResult(
            id="PLC_03",
            expected=expected,
            error_type="timeout",
            error_message="Timeout reached",
        ),
    ]

    stats = evaluate_analysis_stats(cases, "qwen3:4b-instruct")

    assert stats is not None
    assert stats.llm_model == "qwen3:4b-instruct"
    assert stats.total_attempts == 3

    assert stats.category_accuracy == pytest.approx(1 / 3)
    assert stats.priority_accuracy == pytest.approx(2 / 3)
    assert stats.requires_review_accuracy == pytest.approx(2 / 3)

    assert stats.exact_match == 1
    assert stats.failed_model == 1
    assert stats.failed_evidence == 0
    assert stats.results == cases


def test_evaluate_analysis_stats_invalid_evidence():
    expected = AlarmAnalysisResult(
        category="electrical",
        priority="high",
        requires_review=False,
    )

    cases = [
        EvaluationCaseResult(
            id="PLC_01",
            expected=expected,
            error_type="invalid_evidence",
            error_message="Invalid evidence",
        )
    ]

    stats = evaluate_analysis_stats(cases, "qwen3:4b-instruct")

    assert stats is not None
    assert stats.failed_evidence == 1
    assert stats.failed_model == 0
    assert stats.exact_match == 0
    assert stats.category_accuracy == 0.0


def test_evaluate_analysis_stats_empty():
    result = evaluate_analysis_stats([], "qwen3:4b-instruct")

    assert result is None
