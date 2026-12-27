Source: https://github.com/Tasshack/dreame-vacuum
Protocol commit: fec086caf064f2681e8bcc7be20a0d0ef54f444d (v2.0.3).
Initial extraction / remaining files: f5b8472b8e2e4bb3dff7bc2a81a5fd594eca9585.
License: MIT (included in LICENSE).

protocol.py contains the original imports (except MiIOProtocol), DREAME_STRINGS,
DREAME_CLIENT_ROOT_CA,
logger, _run_callback and DreameVacuumDreameHomeCloudProtocol from
custom_components/dreame_vacuum/dreame/protocol.py.
types.py contains only RestartableTimer with its standard-library imports.
exceptions.py is copied unchanged. No Home Assistant dependency is included.
The cloud protocol implementation, including its custom TLS transport, is upstream code.
The v2.0.3 update adds server certificate, handshake signature and Finished
verification for TLS 1.2/1.3, and expiry of idle HTTP keep-alive connections.
No Mi Home or Home Assistant classes are included. Device commands and map
formats in our backend are separate and are not updated by this extraction.
Earlier communication was used with the user's Dreame account; the v2.0.3
update is verified without account credentials or robot commands.
