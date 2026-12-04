import { NextResponse, type NextRequest } from "next/server";

/** 1) Redirection d'ERGONOMIE : sans cookie de session on va directement à /login. Ce n'est PAS une
 *     protection : la présence du cookie ne prouve rien, et chaque appel d'API est authentifié et
 *     autorisé par Django. Ne jamais s'appuyer sur ce fichier pour la sécurité.
 *  2) Content-Security-Policy stricte avec nonce par requête : seuls les scripts portant le nonce
 *     s'exécutent (défense en profondeur contre le XSS ; React échappe déjà tout rendu). */
const PUBLIC_PREFIXES = ["/login", "/forgot-password", "/reset-password", "/activate"];
const isDev = process.env.NODE_ENV !== "production";

function contentSecurityPolicy(nonce: string): string {
  return [
    "default-src 'self'",
    // 'strict-dynamic' : les scripts chargés par un script de confiance héritent de la confiance.
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${isDev ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'", // styles en ligne de Radix/Sonner ; pas d'exécution de code
    "img-src 'self' data: blob:",
    "font-src 'self'",
    "connect-src 'self'", // l'API est sur le même domaine : aucun appel vers un tiers possible
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const hasSession = request.cookies.has("sessionid");
  const isPublic = PUBLIC_PREFIXES.some((p) => pathname === p || pathname.startsWith(`${p}/`));

  if (!hasSession && !isPublic) {
    const url = request.nextUrl.clone();
    url.pathname = "/login";
    url.search = pathname === "/" ? "" : `?next=${encodeURIComponent(pathname + request.nextUrl.search)}`;
    return NextResponse.redirect(url);
  }
  if (hasSession && pathname === "/login") {
    const url = request.nextUrl.clone();
    url.pathname = "/dashboard";
    url.search = "";
    return NextResponse.redirect(url);
  }

  const nonce = btoa(crypto.randomUUID());
  const csp = contentSecurityPolicy(nonce);
  const headers = new Headers(request.headers);
  headers.set("x-nonce", nonce);
  headers.set("Content-Security-Policy", csp); // Next applique le nonce à ses propres scripts
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

export const config = {
  matcher: ["/((?!api|health|_next/static|_next/image|favicon.ico|.*\\..*).*)"],
};
