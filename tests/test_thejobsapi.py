import os
import unittest
from unittest.mock import patch

from scripts import collect_thejobsapi as collector

JOB = {
    "title": "Engineer", "organization": "Example", "url": "https://example.invalid/job",
    "locations": [{"country": "US", "city": "Austin"}], "work_arrangement": "hybrid",
    "salary": {"min": 80000, "max": 100000, "currency": "USD", "period": "YEAR"},
}


@patch.object(collector.requests, "get")
class CollectorTests(unittest.TestCase):
    def test_preview_never_uses_account_or_imports(self, get):
        get.return_value.status_code = 200
        get.return_value.json.return_value = {"jobs": [JOB, None, {}, dict(JOB, country="CA")]}
        with patch.dict(os.environ, THEJOBSAPI_KEY="ignored"), patch("sys.argv", ["preview", "Engineer"]), \
                patch("builtins.print") as output:
            collector.main()
        self.assertEqual(output.call_count, 2)
        self.assertTrue(get.call_args.args[0].endswith("/demo/jobs"))
        self.assertEqual(get.call_args.kwargs["headers"], {})

    def test_annual_ceiling_survives_without_a_floor(self, get):
        job = dict(JOB, salary=dict(JOB["salary"], min=0))
        row = collector.normalize(job)
        self.assertIsNone(row["job_min_salary"])
        self.assertEqual(row["job_max_salary"], 100000)
        job["salary"].update(period="WEEK", max=1500)
        self.assertIsNone(collector.normalize(job)["job_max_salary"])

    def test_account_search_is_bounded_and_skips_hourly_pay(self, get):
        get.return_value.status_code = 200
        hourly = dict(JOB, salary=dict(JOB["salary"], period="HOUR"))
        get.return_value.json.return_value = {"jobs": [JOB] + [hourly] * 30}
        jobs = collector.fetch_jobs("Engineer", "test")
        self.assertEqual(len(jobs), 25)
        self.assertEqual(jobs[0]["job_min_salary"], 80000)
        self.assertIsNone(jobs[1]["job_min_salary"])
        self.assertEqual(get.call_args.kwargs["headers"], {"Authorization": "Bearer test"})
        self.assertEqual(get.call_args.kwargs["params"]["country"], "US")

    def test_failure_is_not_an_empty_search(self, get):
        get.return_value.status_code = 429
        with self.assertRaisesRegex(SystemExit, "HTTP 429"):
            collector.fetch_jobs("Engineer", "test")
        get.side_effect = collector.requests.Timeout("private")
        with self.assertRaises(SystemExit) as error:
            collector.fetch_jobs("Engineer", "private")
        self.assertNotIn("private", str(error.exception))
