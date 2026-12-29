from pathlib import Path
from api_integrations.alarms_analysis.models import (
    AlarmNoteRequest,
    EvaluationCaseResult,
    EvaluationStats,
    GoldenCase,
    AlarmAnalysisResult,
)
from api_integrations.alarms_analysis.analyzer import analyze_alarm_note
import ollama, httpx, json
from pydantic import ValidationError


def evaluation_runner():
    ROOT = Path(__file__).resolve().parent
    file_path = ROOT / "alarm_cases.json"
    source_data = parse_source_data(file_path)
    cases = []
    for data in source_data:
        result = analyze_evaluation_case_result(data)
        cases.append(result)
    print(cases)


def parse_source_data(path: str | Path) -> list[GoldenCase]:
    file_path = Path(path)
    with open(file_path, "r", encoding="utf-8") as file:
        data_list = json.load(file)
        results = []
        if data_list is not None:
            for data in data_list:
                result = GoldenCase.model_validate(data)
                results.append(result)
    return results


def analyze_evaluation_case_result(data: GoldenCase) -> EvaluationCaseResult:
    error_message = None
    error_type = None
    actual = None
    try:
        analysis = analyze_alarm_note(data.note)
        actual = AlarmAnalysisResult(
            category=analysis.category,
            priority=analysis.priority,
            requires_review=analysis.requires_review,
        )
    except ollama.ResponseError as e:
        error_type = "model_error"
        error_message = str(e) or "Ollama model error"
    except httpx.TimeoutException as e:
        error_type = "timeout"
        error_message = str(e) or "Ollama request timed out"
    except ValidationError as e:
        if any(error["type"] == "json_invalid" for error in e.errors()):
            error_type = "invalid_json"
        else:
            error_type = "invalid_schema"
        error_message = str(e)
    except ValueError as e:
        error_type = "invalid_evidence"
        error_message = str(e)
    except ConnectionError as e:
        error_type = "connection"
        error_message = str(e)
    return EvaluationCaseResult(
        id=data.id,
        expected=data.expected,
        actual=actual,
        error_type=error_type,
        error_message=error_message,
    )


def evaluate_analysis_stats(
    data_list: list[EvaluationCaseResult],
    llm_model: str,
) -> EvaluationStats | None:
    total_attempts = len(data_list)
    if total_attempts == 0:
        return None

    correct_category = count_correct(data_list, "category")
    correct_priority = count_correct(data_list, "priority")
    correct_requires_review = count_correct(data_list, "requires_review")
    exact_match = sum(
        d.actual is not None and d.actual == d.expected for d in data_list
    )
    category_accuracy = correct_category / total_attempts
    priority_accuracy = correct_priority / total_attempts
    requires_review_accuracy = correct_requires_review / total_attempts
    failed_evidence = sum(d.error_type == "invalid_evidence" for d in data_list)

    failed_model = sum(
        data.error_type is not None and data.error_type != "invalid_evidence"
        for data in data_list
    )
    return EvaluationStats(
        llm_model=llm_model,
        category_accuracy=category_accuracy,
        priority_accuracy=priority_accuracy,
        requires_review_accuracy=requires_review_accuracy,
        exact_match=exact_match,
        results=data_list,
        total_attempts=total_attempts,
        failed_model=failed_model,
        failed_evidence=failed_evidence,
    )


def count_correct(
    data_list: list[EvaluationCaseResult],
    field: str,
) -> int:
    return sum(
        data.actual is not None
        and getattr(data.actual, field) == getattr(data.expected, field)
        for data in data_list
    )
