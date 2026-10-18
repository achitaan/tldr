"""Keep one-use OAuth callback credentials out of local HTTP logs."""
import logging
import re

_CALLBACK_QUERY = re.compile(r'(/api/youtube/callback/)\?[^\s"\']+')


class OAuthCallbackFilter(logging.Filter):
    def filter(self, record):
        def redact(value):
            return _CALLBACK_QUERY.sub(r'\1?[redacted]', value) if isinstance(value, str) else value
        record.msg = redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(redact(value) for value in record.args)
        elif isinstance(record.args, dict):
            record.args = {key: redact(value) for key, value in record.args.items()}
        return True
