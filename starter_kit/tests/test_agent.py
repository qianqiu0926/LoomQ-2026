import json
import re
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from loomq import agent
from loomq.ir import parse_qasm2
from loomq.simulator import exact_probabilities


def completion(payload):
    content = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


class LocalModelHandler(BaseHTTPRequestHandler):
    calls = 0

    def log_message(self, *_args):
        return

    def do_POST(self):
        type(self).calls += 1
        length = int(self.headers["Content-Length"])
        request = json.loads(self.rfile.read(length))
        plan = {
            "task": "quantum_program",
            "intent": {"family": "ghz", "qubits": 3, "measure_all": True},
            "qasm": "",
            "explanation": "local compatible endpoint",
        }
        body = json.dumps(completion(plan)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.server.last_request = request


class AgentTests(unittest.TestCase):
    def test_real_openai_compatible_transport_is_used(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), LocalModelHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        environment = {
            "LOOMQ_LLM_BASE_URL": f"http://127.0.0.1:{server.server_port}",
            "LOOMQ_LLM_API_KEY": "local-test-key",
            "LOOMQ_LLM_MODEL": "local-test-model",
            "LOOMQ_LLM_TIMEOUT_SECONDS": "2",
        }
        LocalModelHandler.calls = 0
        try:
            with mock.patch.dict("os.environ", environment, clear=True):
                reply = agent.chat("生成三比特 GHZ 态")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual(LocalModelHandler.calls, 1)
        self.assertEqual(server.last_request["model"], "local-test-model")
        self.assertIn("OPENQASM 2.0;", reply)

    def test_ghz_generation_calls_model_then_uses_verified_builder(self):
        plan = {
            "task": "quantum_program",
            "intent": {"family": "ghz", "qubits": 5, "target_bits": None, "measure_all": True},
            "qasm": "this model artifact is intentionally unusable",
            "explanation": "五比特最大纠缠。",
        }
        with mock.patch.object(agent.llm_client, "chat_completion", return_value=completion(plan)) as call:
            reply = agent.chat("请做一个五比特最大纠缠态并测量")
        self.assertEqual(call.call_count, 1)
        qasm = re.search(r"OPENQASM 2\.0;.*?(?=^```)", reply, re.DOTALL | re.MULTILINE).group(0)
        self.assertEqual(exact_probabilities(parse_qasm2(qasm)), {"00000": 0.5, "11111": 0.5})

    def test_backend_selection_is_computed_from_catalog(self):
        plan = {
            "task": "backend_selection",
            "backend_constraints": {
                "min_qubits": 15,
                "kinds": ["simulator"],
                "queue": "none",
                "costs": ["free"],
                "requires_account": False,
                "platforms": [],
            },
            "answer_ids": ["braket_cloud"],
            "explanation": "需要本地免费模拟器。",
        }
        with mock.patch.object(agent.llm_client, "chat_completion", return_value=completion(plan)):
            reply = agent.chat("15 比特、零排队、免费且无需账号")
        self.assertIn("braket_local_simulator", reply)
        self.assertNotIn("`braket_cloud`", reply)

    def test_malformed_json_triggers_bounded_repair(self):
        plan = {
            "task": "quantum_program",
            "intent": {"family": "bell", "qubits": 2, "measure_all": True},
            "qasm": "",
            "explanation": "Bell state",
        }
        responses = [completion("not json"), completion(plan)]
        with mock.patch.object(agent.llm_client, "chat_completion", side_effect=responses) as call:
            reply = agent.chat("生成 Bell 态")
        self.assertEqual(call.call_count, 2)
        self.assertIn("OPENQASM 2.0;", reply)


if __name__ == "__main__":
    unittest.main()
