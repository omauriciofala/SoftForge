import * as React from "react";

type MockIconProps = React.SVGProps<SVGSVGElement> & {
  size?: number | string;
  stroke?: number | string;
};

const iconCache = new Map<string, React.ComponentType<MockIconProps>>();

export function createTablerIcon(name: string): React.ComponentType<MockIconProps> {
  const existing = iconCache.get(name);
  if (existing) {
    return existing;
  }

  const MockTablerIcon = React.forwardRef<SVGSVGElement, MockIconProps>(
    ({ size = 16, stroke: _stroke, className, ...rest }, ref) => (
      <svg
        ref={ref}
        data-tabler-icon={name}
        width={size}
        height={size}
        className={className}
        aria-hidden="true"
        {...rest}
      />
    ),
  );
  MockTablerIcon.displayName = name;
  iconCache.set(name, MockTablerIcon);
  return MockTablerIcon;
}

export const tablerIconsProxy = new Proxy<Record<string, unknown>>(
  { __esModule: true },
  {
    get(target, prop) {
      if (prop in target) {
        return target[prop as string];
      }
      if (typeof prop === "string" && prop !== "then" && prop !== "default") {
        return createTablerIcon(prop);
      }
      return undefined;
    },
  },
);
