from api_integrations.alarms_analysis.evals.runner import analyze_evaluation_case_result
from unittest.mock import patch
import httpx, ollama, pytest
from pydantic import ValidationError
from api_integrations.alarms_analysis.models import AlarmNoteAnalysis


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
