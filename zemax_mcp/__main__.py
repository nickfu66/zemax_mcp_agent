import sys

from . import cli, server


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # 无参数 / MCP 专用参数 → stdio 服务器；其余 → CLI（list/describe/call/playbook/probe）
    if not argv or argv[0] in ("--selftest", "--fallback", "--jsonrpc", "--serve"):
        return server.main(argv)
    return cli.main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
