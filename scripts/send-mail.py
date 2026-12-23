#!/usr/bin/env python3
import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request


def replace_template_vars(html_content, variables):
    """
    Replace Twig-style variables in HTML content
    Supports both {{ variable }} and {% if variable %}...{% endif %} (simple replacement)
    """
    if not variables:
        return html_content

    result = html_content

    for key, value in variables.items():
        # Replace {{ variable }} style
        result = result.replace('{{ ' + key + ' }}', str(value))
        result = result.replace('{{' + key + '}}', str(value))

        # Also support simple conditionals by removing empty ones
        # This is a simple approach - not full Twig rendering
        if not value or value == '':
            # Remove blocks with empty variables
            # Remove {% if key %}...{% endif %} blocks for empty values
            pattern = r'\{%\s*if\s+' + re.escape(key) + r'\s*%\}.*?\{%\s*endif\s*%\}'
            result = re.sub(pattern, '', result, flags=re.DOTALL)

    return result


def post(url, data, headers=None):
    """POST to Google. Returns the answer (JSON) or raises an error with Google's explanation."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, headers or {}), timeout=30) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{url} answered {e.code}: {e.read().decode('utf-8', 'replace')[:500]}")


def send_email(html_body, to, subject):
    """
    Send the email from the MMB tools' Gmail account, through Google's API. The account's keys are in the
    container's environment (CLIENT_ID, CLIENT_SECRET, REFRESH_TOKEN)
    """
    try:
        token = post('https://oauth2.googleapis.com/token', urllib.parse.urlencode({
            'client_id': os.environ['CLIENT_ID'],
            'client_secret': os.environ['CLIENT_SECRET'],
            'refresh_token': os.environ['REFRESH_TOKEN'],
            'grant_type': 'refresh_token',
        }).encode())['access_token']

        # One line per header: a line break in the address or the subject would add headers of its own
        to, subject = ' '.join(to.split()), ' '.join(subject.split())
        html_body = html_body.rstrip('\n')
        message = f'To: {to}\nSubject: {subject}\nContent-Type: text/html; charset=UTF-8\n\n{html_body}'

        post('https://gmail.googleapis.com/gmail/v1/users/me/messages/send',
             json.dumps({'raw': base64.urlsafe_b64encode(message.encode()).decode()}).encode(),
             {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'})
        return True, "✅ Email sent successfully"

    except KeyError as e:
        return False, f"❌ Email sending failed: {e} is missing"
    except Exception as e:
        return False, f"❌ Email sending failed\n{e}"


def main():
    parser = argparse.ArgumentParser(description='Send an email from the MMB tools account (Gmail)')
    parser.add_argument('--to', required=True, help='Recipient email address')
    parser.add_argument('--subject', required=True, help='Email subject')

    # Allow either HTML content or file path
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--html', help='HTML body content as string')
    group.add_argument('--html-file', help='Path to HTML file')

    # Template variables as JSON string
    parser.add_argument('--vars', help='Template variables as JSON string (e.g., \'{"name":"value"}\')')

    args = parser.parse_args()

    # Read HTML body from file or use provided string
    if args.html_file:
        try:
            with open(args.html_file, 'r', encoding='utf-8') as f:
                html_body = f.read()
        except Exception as e:
            print(f"❌ Error reading HTML file: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        html_body = args.html

    # Parse template variables if provided
    variables = {}
    if args.vars:
        try:
            variables = json.loads(args.vars)
        except json.JSONDecodeError as e:
            print(f"❌ Error parsing variables JSON: {e}", file=sys.stderr)
            sys.exit(1)

    # Replace template variables
    if variables:
        html_body = replace_template_vars(html_body, variables)

    # Send email
    success, message = send_email(html_body, args.to, args.subject)
    print(message)

    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
