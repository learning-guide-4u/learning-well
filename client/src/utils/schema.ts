import * as z from 'zod/mini';

// Zod can speed itself up by creating code from text. The security policy of the page forbids that,
// so Zod must not even try. This runs before any schema is made, because schemas import `z` from here.
z.config({ jitless: true });

export { z };
