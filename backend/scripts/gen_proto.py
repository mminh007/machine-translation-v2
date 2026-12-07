"""Generate Python gRPC stubs from protos/tutor_chat.proto with relative imports."""

from __future__ import annotations

from pathlib import Path
import sys

from grpc_tools import protoc


def main() -> int:
    backend_dir = Path(__file__).resolve().parents[1]
    repo_root = backend_dir.parent
    proto_dir = repo_root / "protos"
    proto_file = proto_dir / "tutor_chat.proto"
    out_dir = backend_dir / "app" / "proto_gen"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "__init__.py").write_text(
        '"""Generated protobuf and gRPC stubs for langs.tutor.v1."""\n',
        encoding="utf-8",
    )

    args = [
        "grpc_tools.protoc",
        f"-I{proto_dir}",
        f"--python_out={out_dir}",
        f"--grpc_python_out={out_dir}",
        str(proto_file),
    ]
    exit_code = protoc.main(args)
    if exit_code != 0:
        return exit_code

    grpc_stub = out_dir / "tutor_chat_pb2_grpc.py"
    content = grpc_stub.read_text(encoding="utf-8")
    fixed = content.replace(
        "\nimport tutor_chat_pb2 as tutor__chat__pb2",
        "\nfrom . import tutor_chat_pb2 as tutor__chat__pb2",
    )
    if fixed != content:
        grpc_stub.write_text(fixed, encoding="utf-8")

    print(f"Generated protobuf stubs in {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
