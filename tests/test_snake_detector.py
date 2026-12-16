import sys
import types
import unittest
from unittest.mock import MagicMock, patch

import requests

import config
import snake_detector


class SnakeDetectorTests(unittest.TestCase):
    def setUp(self):
        snake_detector.last_alert = 0

    def test_config_has_safe_model_path_and_no_hardcoded_token(self):
        self.assertEqual(config.MODEL_PATH, "./snake_model.pt")
        self.assertEqual(config.TELEGRAM_BOT_TOKEN, "")
        self.assertEqual(config.TELEGRAM_CHAT_ID, "")

    def test_classify_risk_thresholds(self):
        self.assertEqual(snake_detector.classify_risk(0.95), "HIGH RISK")
        self.assertEqual(snake_detector.classify_risk(0.85), "MEDIUM RISK")
        self.assertEqual(snake_detector.classify_risk(0.75), "LOW RISK")

    def test_send_telegram_message_skips_when_unconfigured(self):
        with (
            patch.object(config, "TELEGRAM_BOT_TOKEN", ""),
            patch.object(config, "TELEGRAM_CHAT_ID", ""),
        ):
            self.assertFalse(snake_detector.send_telegram_message("hello"))

    def test_send_telegram_message_posts_when_configured(self):
        mock_response = MagicMock()
        mock_response.raise_for_status.return_value = None
        with (
            patch.object(config, "TELEGRAM_BOT_TOKEN", "test-token"),
            patch.object(config, "TELEGRAM_CHAT_ID", "12345"),
            patch.object(config, "TELEGRAM_URL", "https://api.telegram.org/bottest-token"),
            patch("requests.post", return_value=mock_response) as mock_post,
        ):
            self.assertTrue(snake_detector.send_telegram_message("alert"))
            mock_post.assert_called_once()
            _, kwargs = mock_post.call_args
            self.assertEqual(kwargs["data"]["chat_id"], "12345")
            self.assertEqual(kwargs["data"]["text"], "alert")
            self.assertEqual(kwargs["timeout"], 10)

    def test_send_telegram_message_handles_request_exception(self):
        with (
            patch.object(config, "TELEGRAM_BOT_TOKEN", "test-token"),
            patch.object(config, "TELEGRAM_CHAT_ID", "12345"),
            patch("requests.post", side_effect=requests.RequestException("network error")),
        ):
            self.assertFalse(snake_detector.send_telegram_message("alert"))

    def test_trigger_alert_respects_cooldown(self):
        with (
            patch.object(config, "SAVE_DETECTIONS", False),
            patch.object(config, "ENABLE_SOUND_ALERT", False),
            patch.object(config, "ENABLE_VOICE_ALERT", False),
            patch.object(config, "ENABLE_TELEGRAM_ALERT", True),
            patch.object(config, "ALERT_COOLDOWN", 120),
            patch("snake_detector.send_telegram_message", return_value=True) as mock_msg,
            patch.object(
                snake_detector,
                "time",
                types.SimpleNamespace(time=MagicMock(side_effect=[1000.0, 1050.0])),
            ),
        ):
            self.assertTrue(snake_detector.trigger_alert(frame=object(), confidence=0.92))
            self.assertFalse(snake_detector.trigger_alert(frame=object(), confidence=0.92))
            mock_msg.assert_called_once()

    def test_trigger_alert_honors_telegram_disable_flags(self):
        with (
            patch.object(config, "SAVE_DETECTIONS", True),
            patch.object(config, "ENABLE_SOUND_ALERT", False),
            patch.object(config, "ENABLE_VOICE_ALERT", False),
            patch.object(config, "ENABLE_TELEGRAM_ALERT", False),
            patch.object(config, "ENABLE_TELEGRAM_PHOTO", False),
            patch("snake_detector.save_detection_frame", return_value="detections/a.jpg"),
            patch("snake_detector.send_telegram_message") as mock_msg,
            patch("snake_detector.send_telegram_photo") as mock_photo,
        ):
            result = snake_detector.trigger_alert(frame=object(), confidence=0.91)
            self.assertTrue(result)
            mock_msg.assert_not_called()
            mock_photo.assert_not_called()

    def test_draw_detections_renders_all_boxes_above_threshold(self):
        fake_cv2 = types.SimpleNamespace(
            FONT_HERSHEY_SIMPLEX=0,
            rectangle=MagicMock(),
            putText=MagicMock(),
        )
        box_high = types.SimpleNamespace(conf=[0.95], xyxy=[[10, 5, 50, 60]])
        box_mid = types.SimpleNamespace(conf=[0.85], xyxy=[[70, 30, 110, 90]])
        box_low = types.SimpleNamespace(conf=[0.40], xyxy=[[0, 0, 10, 10]])
        fake_results = [types.SimpleNamespace(boxes=[box_high, box_mid, box_low])]

        with (
            patch.dict(sys.modules, {"cv2": fake_cv2}),
            patch.object(config, "CONF_THRESHOLD", 0.80),
        ):
            detected, best_conf = snake_detector._draw_detections(object(), fake_results)

        self.assertTrue(detected)
        self.assertAlmostEqual(best_conf, 0.95)
        self.assertEqual(fake_cv2.rectangle.call_count, 2)
        self.assertEqual(fake_cv2.putText.call_count, 2)
        # First box has y1=5 -> clamped label y should be 20
        first_text_origin = fake_cv2.putText.call_args_list[0].args[2]
        self.assertEqual(first_text_origin[1], 20)

    def test_main_rejects_invalid_stride_and_missing_source(self, tmp_path=None):
        self.assertEqual(snake_detector.main(["--source", "video.mp4", "--stride", "0"]), 1)
        self.assertEqual(snake_detector.main(["--source", "does-not-exist.jpg"]), 1)


if __name__ == "__main__":
    unittest.main()
