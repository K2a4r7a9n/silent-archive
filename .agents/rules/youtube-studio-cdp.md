---
description: Rules for Chrome CDP 9224 YouTube Studio automation and A/B thumbnail replacement
---

# YouTube Studio Chrome CDP Rules

1. **Connection & Env Guard**: Always connect via `NO_PROXY=127.0.0.1,localhost` to `http://127.0.0.1:9224`. Background daemons (`auto_comment_daemon`, cron workers) MUST use `launch_if_closed=False` and never spawn surprise Chrome windows.
2. **A/B Testing Thumbnail Replacement Flow**:
   - When YouTube Data API (`thumbnails().set`) fails or ignores an upload due to an active Studio Thumbnail Test & Compare lock:
   - Wait for `button#preview-button[aria-label="A/B Testing"]` hydration visibility -> `scroll_into_view_if_needed()` -> `hover()` -> click `Options` (`force=True`) -> click `Upload file` -> click **`Continue`** inside `page.expect_file_chooser(...)` -> wait for `ytcp-button#save` enabled -> click `Save` and wait for `Save` disabled.
3. **Multi-Channel Ownership Check**:
   - Verify the target channel matches the signed-in Studio account (`The Silent Game Archive` vs `The Silent Ambience Archive` vs `The Silent Mobile Archive`) before editing. On YouTube Data API `403 forbidden` custom-thumbnail errors, never attempt to bypass verification gates — surface that **Intermediate Features (phone verification)** is required in Studio.
