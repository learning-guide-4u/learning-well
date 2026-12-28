import { z } from './schema';

const ADDRESS = /^(?:http:\/\/)?(127\.0\.0\.1|localhost):(\d{1,5})\/?$/i;
const ADDRESS_WITHOUT_PORT = /^(?:http:\/\/)?(?:127\.0\.0\.1|localhost)\/?$/i;

/** Checks an address and returns it as http://host:port. Only this computer is accepted. */
const addressSchema = z.pipe(
  z.string(),
  z.transform((text: string, context) => {
    const typed = text.trim();
    const [, host, port] = ADDRESS.exec(typed) ?? [];
    if (host && port && Number(port) >= 1 && Number(port) <= 65535) {
      return `http://${host.toLowerCase()}:${Number(port)}`;
    }
    let message = 'Use an address on this computer, such as 127.0.0.1:8000';
    if (!typed) message = 'Enter the address, such as 127.0.0.1:8000';
    else if (ADDRESS_WITHOUT_PORT.test(typed)) message = 'Add the port, such as 127.0.0.1:8000';
    else if (host) message = 'The port must be between 1 and 65535';
    context.issues.push({ code: 'custom', message, input: text });
    return z.NEVER;
  }),
);

/** Finds common mistakes when copying the token. The token is never changed silently. */
const tokenSchema = z.string().check(
  z.superRefine((token, context) => {
    let message = '';
    if (!token.trim()) message = 'Enter your access token';
    else if (token.startsWith('LUMI_API_TOKEN'))
      message = 'Paste only the part after “LUMI_API_TOKEN=”';
    else if (token.endsWith(' ')) message = 'There is a space at the end. Remove it.';
    else if (token.startsWith(' ')) message = 'There is a space at the start. Remove it.';
    else if (!/^[\x21-\x7e]+$/.test(token))
      message = 'There is a space or an unusual character inside. Copy the token again.';
    if (message) context.addIssue({ code: 'custom', message });
  }),
);

/** What the user enters to sign in: where the backend runs, and the API token. */
export const connectionSchema = z.object({ address: addressSchema, token: tokenSchema });

export type Connection = z.output<typeof connectionSchema>;

/** What a sign-in link holds: where the backend runs, and a code that works once. */
export interface SignInLink {
  address: string;
  code: string;
}

/** Reads the part after # of a link made by the open command. */
export function parseSignInLink(hash: string): SignInLink | null {
  const values = new URLSearchParams(hash.slice(1));
  const address = addressSchema.safeParse(values.get('backend') ?? '').data;
  const code = values.get('code');
  return address && code ? { address, code } : null;
}

/** The address as people write it: 127.0.0.1:8000 */
export function shortAddress(address: string): string {
  return address.replace('http://', '');
}
