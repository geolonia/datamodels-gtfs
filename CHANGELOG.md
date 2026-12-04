# Changelog

All notable changes to `datamodels-gtfs`. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the version numbers follow [Semantic Versioning](https://semver.org/). Before 1.0.0, a minor version may change the command line and the entities written.

## [Unreleased]

### Changed

- A `duplicate-id` problem whose key is a hash (FareRule, Transfer, Attribution without attribution_id) names the hashed columns in its column, without "the hash of"; the message says "the hash of …" in English and "… のハッシュ" in Japanese. Keys of several columns are written the same way, without an English "and": `shape_id, shape_pt_sequence`, `trip_id, start_time` (Frequency), `service_id, date` (CalendarDate).

### Fixed

- `-o` writes to an output that is not a regular file, such as `/dev/null`, `/dev/stdout` or a FIFO; before, it exited with 2 without write access to the output's folder, as the temporary file was made next to it.

## [0.1.0] - 2026-12-04

The first release: every GTFS-JP static type and every GTFS Realtime type of the datamodels.jp `transit` subject, written as NGSI-LD, and `check` for the GTFS-JP v4.0 Part 2 rules that a JSON Schema cannot check (#1).

### Added

- `datamodels-gtfs static`: a GTFS-JP feed (zip or folder) to Agency, FeedInfo, Stop, Route, Shape, Calendar, CalendarDate, Trip, StopTime, Frequency, Transfer, FareAttribute, FareRule and Attribution entities, as NGSI-LD key-values or normalized JSON lines (#2–#9).
  - Entity ids are `urn:ngsi-ld:<Type>:<feedKey>:<ids>`, where the feed key is the publisher's corporate number, a hyphen and a feed name (`--feed-key`).
  - translations.txt becomes LanguageProperty values.
  - Problems are reported in English or Japanese (`--lang`), with the file, line and column; `--problems-json` also writes them as JSON.
  - `--strict` checks at the GTFS-JP level: the international defaults (an empty location_type, route colours, the only agency) are errors instead of being filled in.
- `datamodels-gtfs realtime`: a GTFS Realtime feed to VehiclePosition, TripUpdate and ServiceAlert entities (#10–#12). With `--static`, ids are checked against the GTFS-JP feed, service days come from its calendar, and stop times are compared with its timetable.
- `datamodels-gtfs check`: saved GTFS Realtime snapshots against the GTFS-JP v4.0 Part 2 rules (#14, #15):
  - `stale`: header.timestamp more than 10 minutes older than the fetch time;
  - `uncertain-passed` and `inconsistent-delay` at stop events;
  - `alert-old`: an alert that ended more than a week before the feed time;
  - `trip-dropped`: a trip that leaves the feed before 1 minute after its arrival at the last stop.
- `datamodels-gtfs validate`: entities against the published datamodels.jp schemas (the `validate` extra).
- Properties whose schema format is date or date-time are typed (`Date`, `DateTime`) in normalized form (#13).
- The GTFS Realtime proto from google/transit (Apache-2.0) is vendored with a descriptor built from it, so no code generation is needed; `protobuf` 4.21 or later is the one dependency.

[Unreleased]: https://github.com/geolonia/datamodels-gtfs/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/geolonia/datamodels-gtfs/releases/tag/v0.1.0
