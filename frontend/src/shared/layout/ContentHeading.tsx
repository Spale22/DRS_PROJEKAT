import type { ReactNode } from "react";

type HeadingProps = {
  eyebrow: string;
  title: ReactNode;
  description?: ReactNode;
  aside?: ReactNode;
};

export function PageHeader({
  eyebrow,
  title,
  description,
  aside,
}: HeadingProps) {
  return (
    <div className="content-heading content-heading-page">
      <div className="content-heading-copy">
        <p className="content-heading-eyebrow">{eyebrow}</p>
        <h1>{title}</h1>
        {description && (
          <p className="content-heading-description">{description}</p>
        )}
      </div>
      {aside}
    </div>
  );
}

export function SectionIntro({
  eyebrow,
  title,
  description,
  aside,
}: HeadingProps) {
  return (
    <div className="content-heading">
      <div className="content-heading-copy">
        <p className="content-heading-eyebrow">{eyebrow}</p>
        <h2>{title}</h2>
        {description && (
          <p className="content-heading-description">{description}</p>
        )}
      </div>
      {aside}
    </div>
  );
}
