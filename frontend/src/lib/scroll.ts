/** Scroll a page section into view, honouring reduced motion. */
export function scrollToSection(id: string) {
  const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ? "instant"
    : "smooth";
  requestAnimationFrame(() =>
    document.getElementById(id)?.scrollIntoView({ block: "start", behavior }),
  );
}
