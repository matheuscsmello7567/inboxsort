# Mutation testing (manual)

A test that has never failed proves nothing. `uv run python scripts/mutation.py` applies each mutation below to one file, runs the whole suite with coverage off (so only a failing assertion counts as a kill), then restores the file and checks it by SHA-256 before the next one.

Each mutation is a bug someone could plausibly write: a parser limit loosened, a privacy guard removed, a defense against prompt injection deleted, escaping dropped.

## Run of 2026-12-14

46 of 46 mutations killed

| # | Mutation | File | Killed by (first failing test) |
| --- | --- | --- | --- |
| M1 | message size not capped | `src/inboxsort/mime.py` | test_mime.py::test_message_over_the_size_limit_is_truncated_and_flagged |
| M2 | part count not capped | `src/inboxsort/mime.py` | test_mime.py::test_too_many_parts_stops_the_walk |
| M3 | nesting depth not capped | `src/inboxsort/mime.py` | test_mime.py::test_nesting_deeper_than_the_limit_is_not_walked |
| M4 | attachment count not capped | `src/inboxsort/mime.py` | test_mime.py::test_too_many_attachments_are_counted_up_to_the_limit |
| M5 | body text not capped | `src/inboxsort/mime.py` | test_mime.py::test_body_text_is_capped |
| M6 | CR/LF kept in headers (header injection) | `src/inboxsort/mime.py` | test_mime.py::test_header_injection_through_encoded_word_is_flattened_and_flagged |
| M7 | encoded CR/LF not flagged | `src/inboxsort/mime.py` | test_mime.py::test_header_injection_through_encoded_word_is_flattened_and_flagged |
| M8 | bytes-to-bytes codec accepted as a charset | `src/inboxsort/mime.py` | test_mime.py::test_unknown_charset_falls_back_and_is_flagged |
| M9 | script text kept from HTML | `src/inboxsort/mime.py` | test_mime.py::test_html_only_body_becomes_text_without_scripts_and_links_are_collected |
| M10 | attachment path kept in its name | `src/inboxsort/mime.py` | test_mime.py::test_attachments_are_metadata_only |
| M11 | attachments treated as body text | `src/inboxsort/mime.py` | test_cli.py::test_phishing_example_is_flagged |
| M12 | link list not capped | `src/inboxsort/mime.py` | test_mime.py::test_link_hosts_are_capped_and_deduplicated |
| M13 | mbox message not capped | `src/inboxsort/sources.py` | test_sources.py::test_a_huge_mbox_message_is_not_held_in_memory |
| M14 | message count not capped | `src/inboxsort/sources.py` | test_cli.py::test_max_messages |
| M15 | symlinks followed | `src/inboxsort/sources.py` | test_sources.py::test_symlinks_are_skipped_whatever_the_platform |
| M16 | error names the whole path | `src/inboxsort/sources.py` | test_sources.py::test_missing_path_is_an_error_that_names_only_the_file |
| M17 | addresses not redacted | `src/inboxsort/redact.py` | test_llm.py::test_prompt_fences_the_message_and_redacts_it |
| M18 | long numbers not redacted | `src/inboxsort/redact.py` | test_llm.py::test_prompt_fences_the_message_and_redacts_it |
| M19 | rules: header signal ignored (list-unsubscribe) | `src/inboxsort/rules.py` | test_rules.py::test_list_unsubscribe_header_means_bulk_mail |
| M20 | rules: promotion urgency raises priority | `src/inboxsort/rules.py` | test_rules.py::test_keyword_rules[50% |
| M21 | display-name spoof not flagged | `src/inboxsort/rules.py` | test_cli.py::test_phishing_example_is_flagged |
| M22 | risky attachment not flagged | `src/inboxsort/rules.py` | test_cli.py::test_phishing_example_is_flagged |
| M23 | prompt injection not flagged | `src/inboxsort/rules.py` | test_cli.py::test_phishing_example_is_flagged |
| M24 | prompt: nonce not checked against the message | `src/inboxsort/llm.py` | test_llm.py::test_prompt_refuses_a_message_holding_the_nonce |
| M25 | prompt: message sent unredacted | `src/inboxsort/llm.py` | test_llm.py::test_prompt_fences_the_message_and_redacts_it |
| M26 | prompt: model not told the mail is data | `src/inboxsort/llm.py` | test_llm.py::test_prompt_fences_the_message_and_redacts_it |
| M27 | verdict: extra keys accepted | `src/inboxsort/llm.py` | test_llm.py::test_anything_else_is_invalid[{"category": |
| M28 | verdict: reply with a link kept | `src/inboxsort/llm.py` | test_llm.py::test_reply_with_a_link_address_or_markup_is_dropped[pague |
| M29 | LLM call budget not enforced | `src/inboxsort/llm.py` | test_cli.py::test_max_calls_caps_the_llm |
| M30 | nonce not random | `src/inboxsort/llm.py` | test_llm.py::test_nonce_factory_default_is_random |
| M31 | plain http allowed to any host (key in clear) | `src/inboxsort/llm.py` | test_cli.py::test_input_errors_exit_2[tail1-base |
| M32 | credentials allowed in base_url | `src/inboxsort/llm.py` | test_llm.py::test_bad_base_urls_are_refused_without_echo[https://user@llm.example.com] |
| M33 | redirects followed (the key goes to another host) | `src/inboxsort/providers/http.py` | test_http.py::test_redirects_are_not_followed[/see-other-303] |
| M34 | proxy settings from the environment honoured | `src/inboxsort/providers/http.py` | test_http.py::test_proxy_settings_from_the_environment_are_ignored |
| M35 | no overall deadline (slow drip wins) | `src/inboxsort/providers/http.py` | test_http.py::test_a_dripping_server_hits_the_overall_deadline |
| M36 | the key follows --base-url to any host | `src/inboxsort/cli.py` | test_cli.py::test_key_goes_to_a_custom_endpoint_only_when_trusted |
| M37 | malformed key accepted (traceback leak) | `src/inboxsort/cli.py` | test_cli.py::test_malformed_key_is_refused_without_echo[sk-x\n] |
| M38 | labels checked only after the LLM calls | `src/inboxsort/cli.py` | test_cli.py::test_labels_for_unknown_messages_fail_before_any_llm_call |
| M39 | subject not redacted in the report | `src/inboxsort/service.py` | test_service.py::test_report_subject_is_redacted_and_capped |
| M40 | HTML report not escaped (XSS) | `src/inboxsort/render.py` | test_render.py::test_html_is_escaped_and_locked_down |
| M41 | page without Content-Security-Policy | `src/inboxsort/render.py` | test_render.py::test_html_is_escaped_and_locked_down |
| M42 | Markdown mentions and autolinks not defused | `src/inboxsort/render.py` | test_render.py::test_markdown_defuses_links_mentions_and_tables |
| M43 | report name may leave the directory | `src/inboxsort/store.py` | test_render.py::test_directory_store_writes_inside_only |
| M44 | terminal escapes printed from file names | `src/inboxsort/cli.py` | test_cli.py::test_console_safe_strips_terminal_escapes |
| M45 | Email repr prints the body | `src/inboxsort/models.py` | test_mime.py::test_repr_hides_the_body_and_the_address |
| M46 | accuracy: wrong hits counted | `src/inboxsort/evaluate.py` | test_evaluate.py::test_metrics |
