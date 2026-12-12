// Imported first by main.tsx, before any module builds a schema (ST-WEB-01): Zod never tries `new Function`, which the
// content security policy refuses (Trusted Types). Its schemas then validate without compiled code, as fast for our
// form sizes.
import { z } from 'zod';

z.config({ jitless: true });
