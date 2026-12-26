#!/usr/bin/env python3
"""The few AWS calls scripts/cloud/test-box.sh makes, for a place with no AWS CLI. Standard library
only. It takes the CLI's own command lines and prints what the CLI's `--output text` prints:

    aws_lite.py --region R ec2 describe-instances --instance-ids ID --query ... --output text
    aws_lite.py --region R ec2 start-instances|stop-instances --instance-ids ID --output text
    aws_lite.py --region R ssm send-command --instance-ids ID --document-name D --comment C
                --parameters JSON --query Command.CommandId --output text
    aws_lite.py --region R ssm get-command-invocation --command-id C --instance-id ID
                --query [Status,StandardOutputContent] --output text

The answers' parts are fixed (--query and --output are read and ignored). Credentials come from
AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY and, for a temporary key, AWS_SESSION_TOKEN; they are only
signed with, never printed. Exits as the CLI does: 254 when AWS refused, 255 with no answer. The
signature is AWS Signature Version 4 (https://docs.aws.amazon.com/IAM/latest/UserGuide/
reference_sigv-create-signed-request.html); tests/test_test_box.py checks it.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request


def _hmac(key: bytes, text: str) -> bytes:
    return hmac.new(key, text.encode(), hashlib.sha256).digest()


def signed_headers(
    *, host: str, region: str, service: str, body: bytes, headers: dict[str, str], key: str,
    secret: str, token: str | None, now: dt.datetime,
) -> dict[str, str]:  # fmt: skip
    """The headers of a signed POST to `https://<host>/`."""
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    sent = {**headers, "host": host, "x-amz-date": stamp}
    if token:
        sent["x-amz-security-token"] = token
    names = sorted(sent)
    canonical = "\n".join(
        [
            "POST",
            "/",
            "",
            *(f"{n}:{sent[n].strip()}" for n in names),
            "",
            ";".join(names),
            hashlib.sha256(body).hexdigest(),
        ]
    )
    scope = f"{stamp[:8]}/{region}/{service}/aws4_request"
    to_sign = "\n".join(
        ["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()]
    )
    k = f"AWS4{secret}".encode()
    for part in (stamp[:8], region, service, "aws4_request"):
        k = _hmac(k, part)
    signature = _hmac(k, to_sign).hex()
    sent["authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={key}/{scope}, SignedHeaders={';'.join(names)}, "
        f"Signature={signature}"
    )
    del sent["host"]  # urllib sends it itself
    return sent


def options(argv: list[str]) -> tuple[list[str], dict[str, str]]:
    words, opts = [], {}
    i = 0
    while i < len(argv):
        if argv[i].startswith("--"):
            if i + 1 >= len(argv):
                raise SystemExit(f"aws_lite: {argv[i]} needs a value")
            opts[argv[i][2:]] = argv[i + 1]
            i += 2
        else:
            words.append(argv[i])
            i += 1
    return words, opts


def request(words: list[str], opts: dict[str, str]) -> tuple[str, bytes, dict[str, str]]:
    """The service, the body and the headers of one command line."""
    if words[:1] == ["ec2"]:
        action = {
            "describe-instances": "DescribeInstances",
            "start-instances": "StartInstances",
            "stop-instances": "StopInstances",
        }.get(words[1])
        if action:
            form = {"Action": action, "Version": "2016-11-15", "InstanceId.1": opts["instance-ids"]}
            return (
                "ec2",
                urllib.parse.urlencode(form).encode(),
                {"content-type": "application/x-www-form-urlencoded; charset=utf-8"},
            )
    if words == ["ssm", "send-command"]:
        target = "SendCommand"
        data = {
            "InstanceIds": [opts["instance-ids"]],
            "DocumentName": opts["document-name"],
            "Comment": opts.get("comment", ""),
            "Parameters": json.loads(opts.get("parameters", "{}")),
        }
    elif words == ["ssm", "get-command-invocation"]:
        target = "GetCommandInvocation"
        data = {"CommandId": opts["command-id"], "InstanceId": opts["instance-id"]}
    else:
        raise SystemExit(f"aws_lite: no such call here: {' '.join(words)}")
    headers = {"content-type": "application/x-amz-json-1.1", "x-amz-target": f"AmazonSSM.{target}"}
    return "ssm", json.dumps(data).encode(), headers


def answer(words: list[str], text: str) -> str:
    if words[1] == "describe-instances":
        found = re.search(r"<instanceState>.*?<name>([a-z-]+)</name>", text, re.S)
        return found.group(1) if found else "None"
    if words[0] == "ec2":
        return ""
    data = json.loads(text)
    if words[1] == "send-command":
        return data["Command"]["CommandId"]
    return f"{data['Status']}\t{data.get('StandardOutputContent', '')}"


def main(argv: list[str]) -> int:
    words, opts = options(argv)
    if len(words) != 2:
        raise SystemExit("aws_lite: give a service and a call")
    key, secret = os.environ.get("AWS_ACCESS_KEY_ID"), os.environ.get("AWS_SECRET_ACCESS_KEY")
    if not key or not secret:
        print("aws_lite: no AWS CLI here, and no AWS key in the environment", file=sys.stderr)
        return 253
    region = opts["region"]
    service, body, headers = request(words, opts)
    host = f"{service}.{region}.amazonaws.com"
    req = urllib.request.Request(
        f"https://{host}/",
        data=body,
        headers=signed_headers(
            host=host, region=region, service=service, body=body, headers=headers, key=key,
            secret=secret, token=os.environ.get("AWS_SESSION_TOKEN"),
            now=dt.datetime.now(dt.timezone.utc),  # noqa: UP017 (Python 3.10 on Ubuntu 22.04)
        ),
    )  # fmt: skip
    try:
        with urllib.request.urlopen(req, timeout=30) as got:
            print(answer(words, got.read().decode()))
        return 0
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")
        # Only the error's name: its message may name the instance, the account or the key's user.
        name = re.search(r"<Code>([A-Za-z.]+)</Code>|\"__type\":\"(?:[^\"#]*#)?([A-Za-z]+)\"", text)
        code = next((g for g in name.groups() if g), "") if name else f"HTTP {e.code}"
        print(f"An error occurred ({code})", file=sys.stderr)
        return 254
    except OSError as e:
        print(f"Could not connect to the endpoint URL ({type(e).__name__})", file=sys.stderr)
        return 255


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
