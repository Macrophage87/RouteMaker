/**
 * The link, in a box to select and copy, where neither the share sheet nor the clipboard took it (Stephen 2026-11-22:
 * "It's not intuitive to copy a link when no share sheet"). Under the line that says so (COPY_LINK_FAILED): Copy link's,
 * Share's, and Save's. The whole link is selected as the box takes the focus, so a long press or Ctrl+C copies it.
 * Copy embed code's code shows here too (lib/embedCode.ts). `describedBy` is that line's id, so a screen reader landing on the box hears why it is there.
 */
import { t } from "./lib/i18n.ts";
import { isEmbedCode } from "./lib/embedCode.ts";

export function LinkBox({ link, describedBy }: { link: string; describedBy?: string }) {
  if (!link) return null;
  return (
    <input
      type="text"
      className="link-box"
      readOnly
      value={link}
      aria-label={isEmbedCode(link) ? t("Embed code") : t("Link")}
      aria-describedby={describedBy}
      autoFocus
      onFocus={(event) => event.currentTarget.select()}
      onClick={(event) => event.currentTarget.select()}
    />
  );
}
