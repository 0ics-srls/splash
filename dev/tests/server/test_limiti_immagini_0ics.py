"""0ics: SPLASH_0ICS_NO_IMAGE_LIMITS — images and PDF pages with no ceiling but the context.

Unset or 0, every limit is upstream's (4250b866): 1024 images and 64 PDF pages a request, 32 MiB an image, 64 MiB of
PDF, an aspect of 200 to 1. Set to 1, none of them refuses: how many images and how large is the client's to decide. Any
other value stops the server's start, naming the variable."""

import base64
import dataclasses
import io
import json
import os
import unittest
from contextlib import AbstractContextManager
from unittest import mock

import transformers

from dev.tests import native_peer
from dev.tests.server.test_protocol_python import decode_event
from dev.tests.server_fixtures import (
    FakeRuntime,
    HarnessTestCase,
    ImagePadTokenizer,
    Plan,
    anthropic_body,
    console_written,
    main_args,
    pdf_bytes,
    png_data_url,
    render_pdf,
)
from server import documents, images
from server import protocol as native_wire
from server import server as api

VARIABLE = "SPLASH_0ICS_NO_IMAGE_LIMITS"
MIB = 1024 * 1024
UPSTREAM = images.ImageLimits(
    images=1024, pages=64, image_bytes=32 * MIB, document_bytes=64 * MIB, aspect=200
)
NONE = images.ImageLimits(
    images=None, pages=None, image_bytes=None, document_bytes=None, aspect=None
)


def switched(value: str | None) -> AbstractContextManager[object]:
    """The process environment with the variable at `value`, or without it for None."""
    environ = {key: item for key, item in os.environ.items() if key != VARIABLE}
    if value is not None:
        environ[VARIABLE] = value
    return mock.patch.dict(os.environ, environ, clear=True)


def image_block() -> dict:
    media_type, _, data = png_data_url((30, 200, 30)).partition(";base64,")
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": media_type.removeprefix("data:"),
            "data": data,
        },
    }


def messages_body(count: int) -> dict:
    """A Messages request of `count` images in one user turn, the oldest first."""
    return anthropic_body(
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "these"},
                    *[image_block()] * count,
                ],
            }
        ]
    )


def as_sent(frame: native_wire.RequestFrame) -> native_wire.RequestFrame:
    """`frame` as the real runtime sends it: the fake leaves the id and the deadlines to it."""
    return dataclasses.replace(
        frame,
        request_id=1,
        absolute_deadline_unix_micros=1,
        remaining_deadline_micros=1,
    )


class ImageLimitsTests(HarnessTestCase):
    def test_unset_or_0_keeps_upstreams_limits(self) -> None:
        self.assertEqual(images.image_limits({}), UPSTREAM)
        self.assertEqual(images.image_limits({VARIABLE: "0"}), UPSTREAM)

    def test_1_lifts_every_limit(self) -> None:
        self.assertEqual(images.image_limits({VARIABLE: "1"}), NONE)

    def test_any_other_value_is_an_error_naming_the_variable(self) -> None:
        for value in ("", "2", "true"):
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(ValueError, VARIABLE),
            ):
                images.image_limits({VARIABLE: value})

    def test_a_wrong_value_stops_the_start_before_the_server_listens(self) -> None:
        server = mock.Mock()
        with (
            switched("2"),
            mock.patch.object(api, "parse_args", return_value=main_args(port=8000)),
            mock.patch.object(api, "FrontendServer", return_value=server),
            mock.patch.object(transformers.AutoTokenizer, "from_pretrained"),
            mock.patch.object(api.engine_runtime, "MultiplexedRuntime") as runtime,
            mock.patch.object(api.signal, "signal"),
            mock.patch("sys.stderr", new_callable=io.StringIO) as stderr,
            self.assertRaises(SystemExit) as stopped,
        ):
            api.main()
        self.assertNotIn(stopped.exception.code, (0, None))
        runtime.assert_not_called()
        server.server_activate.assert_not_called()
        console_written()
        self.assertIn(VARIABLE, stderr.getvalue())

    def test_1025_images_pass_the_dialect_and_the_protocol_with_the_variable_on(
        self,
    ) -> None:
        with switched("1"):
            runtime = FakeRuntime(Plan([[4]]))
            harness = self.harness(
                runtime, tokenizer=ImagePadTokenizer(), max_context=131072
            )
            status, _, taken = harness.request(
                "POST", "/v1/messages", messages_body(1025)
            )
            self.assertEqual(status, 200, taken)
            frame = runtime.requests[0].frame
            self.assertEqual(len(frame.image_spans), 1025)
            self.assertTrue(native_wire.serialize_message(as_sent(frame)))

    def test_1025_images_are_refused_as_upstream_with_the_variable_unset_or_0(
        self,
    ) -> None:
        for value in (None, "0"):
            with self.subTest(value=value), switched(value):
                runtime = FakeRuntime()
                harness = self.harness(
                    runtime, tokenizer=ImagePadTokenizer(), max_context=65536
                )
                status, _, refused = harness.request(
                    "POST", "/v1/messages", messages_body(1025)
                )
                self.assertEqual(status, 400, refused)
                self.assertEqual(
                    json.loads(refused)["error"]["message"],
                    "messages.0.content.1.image: requests support at most 1024 images",
                )
                self.assertEqual(runtime.requests, [])

    def test_the_engine_asks_for_the_pixels_of_1025_images_with_the_variable_on(
        self,
    ) -> None:
        event = native_wire.PixelsRequestEvent(91, tuple(range(1025)))
        payload = native_peer.serialize_event(event)
        with switched("1"):
            self.assertEqual(decode_event(payload), event)
        with switched(None), self.assertRaises(native_wire.ProtocolError):
            decode_event(payload)

    def test_a_thousand_images_and_a_pdf_of_300_pages_pass_with_the_variable_on(
        self,
    ) -> None:
        with switched("1"):
            runtime = FakeRuntime(Plan([[4]]))
            harness = self.harness(
                runtime, tokenizer=ImagePadTokenizer(), max_context=1_048_576
            )
            status, _, taken = harness.request(
                "POST", "/v1/messages", messages_body(1000)
            )
            self.assertEqual(status, 200, taken)
            self.assertEqual(len(runtime.requests[0].frame.image_spans), 1000)
            self.assertTrue(
                native_wire.serialize_message(as_sent(runtime.requests[0].frame))
            )
            parts = render_pdf(pdf_bytes(pages=300, width=64, height=64))
            self.assertEqual(len(parts), 600)
            self.assertIn("PDF page 300:", parts[-2]["text"])

    def test_an_image_of_100_mib_and_a_pdf_of_200_mib_are_not_refused_for_their_size(
        self,
    ) -> None:
        with switched("1"):
            raw = bytes(100 * MIB)
            url = "data:image/png;base64," + base64.b64encode(raw).decode()
            self.assertEqual(len(images.decode_data_url(url)), len(raw))
            del raw, url
            parts = render_pdf(pdf_bytes(padding_bytes=200 * MIB))
            self.assertIn("ALPHA 42", parts[0]["text"])
            budget = documents.DocumentBudget(deadline=float("inf"))
            budget.charge(200 * MIB)
            budget.charge_pages(300)

    def test_an_image_500_to_1_is_not_refused_with_the_variable_on(self) -> None:
        with switched("1"):
            height, width = images.smart_resize(32, 16000, images.MAX_PIXELS)
        self.assertGreater(height * width, 0)

    def test_models_declare_no_image_limits_with_the_variable_on(self) -> None:
        with switched("1"):
            harness = self.harness(FakeRuntime(), tokenizer=ImagePadTokenizer())
            status, _, payload = harness.request("GET", "/v1/models")
        self.assertEqual(status, 200)
        for model in json.loads(payload)["data"]:
            limits = model["limits"]
            for name in (
                "images",
                "pdf_pages",
                "image_bytes",
                "pdf_bytes",
                "image_aspect",
            ):
                with self.subTest(model=model["id"], limit=name):
                    self.assertIn(name, limits)
                    self.assertIsNone(limits[name])


if __name__ == "__main__":
    unittest.main()
