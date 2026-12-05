/** Agent B: edit a knowledge-base section, validate it, save and reload the KB. */
export function KbEditor({
  file: _file,
  section: _section,
  onSelect: _onSelect,
}: {
  file: string;
  section: string;
  onSelect: (file: string, section: string) => void;
}) {
  return <p className="text-sm text-muted-foreground">KB editor is coming.</p>;
}
