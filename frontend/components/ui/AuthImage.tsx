"use client";
import { useEffect, useState } from "react";
import { ImageOff } from "lucide-react";
import { fetchImageBlobUrl } from "@/lib/api";
import { useTranslation } from "@/lib/i18n";
import clsx from "clsx";

interface AuthImageProps { imageId: string; alt: string; className?: string; }

/** An <img> for an endpoint that requires the Authorization header. */
export function AuthImage({ imageId, alt, className }: AuthImageProps) {
  const { t } = useTranslation();
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let blobUrl: string | null = null;
    setUrl(null);
    setFailed(false);
    fetchImageBlobUrl(imageId)
      .then((u) => {
        if (cancelled) { URL.revokeObjectURL(u); return; }
        blobUrl = u;
        setUrl(u);
      })
      .catch(() => { if (!cancelled) setFailed(true); });
    return () => {
      cancelled = true;
      if (blobUrl) URL.revokeObjectURL(blobUrl);
    };
  }, [imageId]);

  if (failed) {
    return (
      <span role="img" aria-label={t("imageUnavailable")} title={t("imageUnavailable")}
        className={clsx(className, "flex items-center justify-center min-w-[60px] min-h-[40px] text-text-muted")}>
        <ImageOff size={16} />
      </span>
    );
  }
  if (!url) return <span aria-hidden className={clsx(className, "block min-w-[60px] min-h-[40px] animate-pulse")} />;
  return <img src={url} alt={alt} className={className} />;
}
