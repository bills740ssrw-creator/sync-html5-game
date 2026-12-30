import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ContourLines } from "@/components/contour";
import { SkyArt } from "@/components/sky-art";
import { Skeleton } from "@/components/ui/skeleton";

describe("ContourLines", () => {
  it("renders three decorative ridges that are hidden from assistive tech", () => {
    const { container } = render(<ContourLines className="h-8 w-32" />);
    const svg = container.querySelector("svg");
    expect(svg).toHaveAttribute("aria-hidden", "true");
    expect(container.querySelectorAll("path")).toHaveLength(3);
    expect(svg?.getAttribute("class") ?? "").not.toContain("draw-contour");
  });

  it("uses normalised path lengths and the draw animation when animated", () => {
    const { container } = render(<ContourLines animated />);
    const svg = container.querySelector("svg");
    expect(svg?.getAttribute("class") ?? "").toContain("draw-contour");
    for (const path of Array.from(container.querySelectorAll("path"))) {
      expect(path.getAttribute("pathLength")).toBe("1");
      expect(path.getAttribute("style")).toContain("animation-delay");
    }
  });
});

describe("SkyArt", () => {
  it("is decorative and carries the two counter-rotating orbits", () => {
    const { container } = render(<SkyArt />);
    const svg = container.querySelector("svg");
    expect(svg).toHaveAttribute("aria-hidden", "true");
    expect(container.querySelectorAll(".animate-orbit")).toHaveLength(2);
    expect(container.querySelectorAll(".draw-contour path")).toHaveLength(4);
  });
});

describe("Skeleton", () => {
  it("is hidden from assistive technology and carries the shimmer class", () => {
    const { container } = render(<Skeleton className="h-4 w-24" />);
    const el = container.querySelector("[data-slot='skeleton']");
    expect(el).toHaveAttribute("aria-hidden", "true");
    expect(el?.getAttribute("class") ?? "").toContain("skeleton");
    expect(el?.getAttribute("class") ?? "").toContain("h-4");
  });
});
