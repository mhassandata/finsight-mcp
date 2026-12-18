"""Unit tests for reversible LLM-only payload compaction, no API or database."""
import asyncio
import json
import unittest

from mcp.types import CallToolResult, TextContent

from finsight.metrics import list_business_metrics, get_metric_definition
from finsight.semantic import resolve_business_term
from finsight.payload import (
    adapt_result, compact_text, expand_discovery, llm_payload_scope,
    payload_server_class, summarize_payload,
)


def json_text(data):
    return json.dumps(data, indent=2, ensure_ascii=False)


def tool_result(payload, *, text=None, error=False):
    # MCP v1/v2 expose equivalent camelCase or snake_case field names.
    fields = CallToolResult.model_fields
    return CallToolResult(**{
        "content": [TextContent(type="text", text=json_text(payload) if text is None else text)],
        "structuredContent" if "structuredContent" in fields else "structured_content": payload,
        "isError" if "isError" in fields else "is_error": error,
    })


class TestPayload(unittest.TestCase):
    def test_all_registry_metrics_losslessly_reconstruct(self):
        for category in (None, "lending", "portfolio", "risk"):
            original = list_business_metrics(category)
            text = json_text(original)
            compacted, strategy = compact_text("list_business_metrics", text)
            self.assertEqual(strategy, "registry_columns")
            self.assertLess(len(compacted.encode()), len(text.encode()))
            self.assertEqual(expand_discovery(json.loads(compacted)), original)

    def test_wrapped_discovery_retains_wrapper(self):
        original = {"result": list_business_metrics()}
        compacted, strategy = compact_text("list_business_metrics", json_text(original))
        self.assertEqual(strategy, "registry_columns")
        self.assertEqual(expand_discovery(json.loads(compacted)), original)

    def test_new_registry_schema_not_projected(self):
        original = list_business_metrics()
        original["metrics"][0]["new_governance_field"] = "keep"
        compacted, strategy = compact_text("list_business_metrics", json_text(original))
        self.assertEqual(strategy, "json_minify")
        self.assertEqual(json.loads(compacted), original)

    def test_resolved_and_ambiguous_semantics_complete(self):
        for term in ("GLP", "PAR30", "fee collection", "recovery rate"):
            original = resolve_business_term(term)
            text = json_text(original)
            compacted, strategy = compact_text("resolve_business_term", text)
            self.assertEqual(strategy, "json_minify")
            self.assertEqual(json.loads(compacted), json.loads(text))

    def test_definition_preserves_formulas_and_temporal_rules(self):
        payload = get_metric_definition("par_30")
        text = json_text(payload)
        compacted, _ = compact_text("get_metric_definition", text)
        self.assertEqual(json.loads(compacted), json.loads(text))
        self.assertEqual(json.loads(compacted)["temporal"], json.loads(text)["temporal"])

    def test_financial_values_and_literal_precision_preserved(self):
        original = '''{
            "status": "success", "report_date": "2026-11-30",
            "gross_loan_portfolio": "9061400.93", "ratio": 0.12345678901234567890,
            "rate": 1.00, "value": null,
            "nested":[{"bucket":"0 DPD","count":0}],
            "note":"quotation: \\"; text with spaces; اردو"
        }'''
        compacted, strategy = compact_text("get_historical_portfolio", original)
        self.assertEqual(strategy, "json_minify")
        self.assertIn("0.12345678901234567890", compacted)
        self.assertIn('"rate":1.00', compacted)
        self.assertEqual(json.loads(compacted), json.loads(original))

    def test_error_unknown_and_malformed_text_pass_through(self):
        examples = [
            ("resolve_business_term", json_text(resolve_business_term("revenue"))),
            ("get_historical_portfolio", json_text({"status": "data_unavailable", "date": "2026-12-11"})),
            ("get_server_status", json_text({"status": "degraded"})),
            ("unknown", '{"a": 1}'),
            ("get_risk_summary", 'not JSON'),
            ("get_risk_summary", '{"a": NaN}'),
            ("get_risk_summary", '{"a": 1, "a": 2}'),
            ("get_risk_summary", '[1, 2, 3]'),
            ("get_risk_summary", '{"status": []}'),
        ]
        for name, text in examples:
            self.assertEqual(compact_text(name, text)[0], text)

    def test_already_compact_and_no_expansion(self):
        text = '{"status":"success","active_loans":42}'
        self.assertEqual(compact_text("get_portfolio_summary", text), (text, "already_compact"))

    def test_sdk_copy_preserves_structured_data_and_original_text(self):
        payload = list_business_metrics()
        raw = tool_result(payload)
        raw_snapshot = raw.model_dump()
        transformed, record = adapt_result("list_business_metrics", raw, "compact")
        self.assertIsNot(transformed, raw)
        self.assertEqual(raw.model_dump(), raw_snapshot)
        # All fields other than the model-visible text content are unchanged.
        self.assertEqual(transformed.model_dump(exclude={"content"}),
                         raw.model_dump(exclude={"content"}))
        self.assertEqual(expand_discovery(json.loads(transformed.content[0].text)), payload)
        self.assertTrue(record["compacted"])
        self.assertLess(record["llm_text_bytes"], record["original_text_bytes"])

    def test_original_mode_passthrough_and_measurement(self):
        raw = tool_result(list_business_metrics())
        transformed, record = adapt_result("list_business_metrics", raw, "original")
        self.assertIs(transformed, raw)
        self.assertEqual(record["original_text_bytes"], record["llm_text_bytes"])
        self.assertFalse(record["compacted"])

    def test_error_and_structured_preference_passthrough(self):
        raw = tool_result({"status": "success"}, error=True)
        self.assertIs(adapt_result("get_server_status", raw, "compact")[0], raw)
        raw = tool_result(list_business_metrics())
        transformed, record = adapt_result("list_business_metrics", raw, "compact",
                                           structured_selected=True)
        self.assertIs(transformed, raw)
        self.assertIsNone(record["llm_text_bytes"])

    def test_multiple_blocks_passthrough(self):
        raw = CallToolResult(content=[TextContent(type="text", text="one"),
                                      TextContent(type="text", text="two")])
        transformed, record = adapt_result("get_server_status", raw, "compact")
        self.assertIs(transformed, raw)
        self.assertIsNone(record["original_text_bytes"])

    def test_byte_summary_excludes_unmeasured_and_never_claims_tokens(self):
        raw = tool_result(list_business_metrics())
        records = [adapt_result("list_business_metrics", raw, mode)[1]
                   for mode in ("original", "compact")]
        records.append(adapt_result("list_business_metrics", raw, "compact",
                                    structured_selected=True)[1])
        summary = summarize_payload(records)
        self.assertEqual(summary["observed_llm_tool_calls"], 3)
        self.assertEqual(summary["measured_single_text_calls"], 2)
        self.assertEqual(summary["compacted_calls"], 1)
        self.assertGreater(summary["saved_text_bytes"], 0)
        self.assertIsNone(summarize_payload([])["text_reduction_pct"])


class TestPayloadServerScope(unittest.IsolatedAsyncioTestCase):
    async def test_only_llm_scope_transforms_and_raw_profiler_observes_first(self):
        raw = tool_result(list_business_metrics())
        raw_seen = []

        class FakeProfiledServer:
            use_structured_content = False
            async def call_tool(self, tool_name, arguments=None):
                raw_seen.append((tool_name, arguments, raw.model_dump()))
                return raw

        server = payload_server_class(FakeProfiledServer)()
        records = []
        self.assertIs(await server.call_tool("list_business_metrics", {}), raw)
        with llm_payload_scope("compact", records):
            compacted = await server.call_tool("list_business_metrics", {})
            self.assertIsNot(compacted, raw)
        self.assertIs(await server.call_tool("list_business_metrics", {}), raw)
        self.assertEqual(len(records), 1)
        self.assertEqual(raw_seen, [("list_business_metrics", {}, raw.model_dump())] * 3)

    async def test_concurrent_scopes_do_not_leak(self):
        raw = tool_result(list_business_metrics())

        class FakeServer:
            async def call_tool(self, tool_name, arguments=None):
                await asyncio.sleep(0)
                return raw

        server = payload_server_class(FakeServer)()
        async def task(mode):
            records = []
            with llm_payload_scope(mode, records):
                result = await server.call_tool("list_business_metrics", {})
            return result, records

        (original, a), (compacted, b) = await asyncio.gather(task("original"), task("compact"))
        self.assertIs(original, raw)
        self.assertIsNot(compacted, raw)
        self.assertEqual(len(a), 1)
        self.assertEqual(len(b), 1)
        self.assertFalse(a[0]["compacted"])
        self.assertTrue(b[0]["compacted"])

    async def test_exception_propagates_and_scope_resets(self):
        raw = tool_result(list_business_metrics())

        class FakeServer:
            async def call_tool(self, tool_name, arguments=None):
                if tool_name == "error":
                    raise RuntimeError("transport failed")
                return raw

        server = payload_server_class(FakeServer)()
        records = []
        with self.assertRaisesRegex(RuntimeError, "transport failed"):
            with llm_payload_scope("compact", records):
                await server.call_tool("error", {})
        self.assertEqual(records, [])
        self.assertIs(await server.call_tool("list_business_metrics", {}), raw)


if __name__ == "__main__":
    unittest.main()
