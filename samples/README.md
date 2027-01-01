# Exact sample reconstruction maps

Seven ordered ordinal/metadata maps, 156,084 tuple positions. Licensed CC BY 4.0
as described in [NOTICES](../docs/NOTICES.md). These contain no original tuple values.

Ordinals are one-based CSV records after the header, not file lines or database
addresses. Preserve their order and dimension IDs. The sample header's totalrows
can differ from the original table row count and must not be silently replaced.
Join context strings use a public namespace; this changes the binary header and
CRC, not the recovered typed tuple body. Hashes in metadata refer to that public
encoding. Do not substitute a random sample.
