import unittest
from unittest.mock import MagicMock, patch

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

    def test_trigger_alert_respects_cooldown(self):
        with (
            patch.object(config, "SAVE_DETECTIONS", False),
            patch.object(config, "ENABLE_SOUND_ALERT", False),
            patch.object(config, "ENABLE_VOICE_ALERT", False),
            patch.object(config, "ALERT_COOLDOWN", 120),
            patch("snake_detector.send_telegram_message", return_value=True) as mock_msg,
            patch("snake_detector.time.time", side_effect=[1000.0, 1050.0]),
        ):
            self.assertTrue(snake_detector.trigger_alert(frame=object(), confidence=0.92))
            self.assertFalse(snake_detector.trigger_alert(frame=object(), confidence=0.92))
            mock_msg.assert_called_once()


if __name__ == "__main__":
    unittest.main()
