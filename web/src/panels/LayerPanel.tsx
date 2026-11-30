import type { LayerDef, LegendItem } from "../state/layers";

type Props = {
  layers: LayerDef[];
  visible: Record<string, boolean>;
  onToggle: (id: string) => void;
  legends?: Record<string, LegendItem[]>; // legends that depend on the data, by layer id
  opacity?: Record<string, number>;
  onOpacity?: (id: string, value: number) => void;
};

function Swatch({ item }: { item: LegendItem }) {
  return <span className={`swatch swatch-${item.shape}`} style={{ "--c": item.color } as React.CSSProperties} />;
}

export default function LayerPanel({ layers, visible, onToggle, legends = {}, opacity = {}, onOpacity }: Props) {
  const groups = [...new Set(layers.map((l) => l.group))];
  return (
    <aside className="panel layer-panel" aria-label="Layers">
      <h2>Layers</h2>
      {groups.map((group) => (
        <section key={group}>
          <h3>{group}</h3>
          {layers
            .filter((l) => l.group === group)
            .map((layer) => (
              <div key={layer.id} className="layer-row">
                <label>
                  <input type="checkbox" checked={!!visible[layer.id]} onChange={() => onToggle(layer.id)} />
                  {layer.label}
                </label>
                {visible[layer.id] && layer.opacity && onOpacity && (
                  <input
                    type="range"
                    className="opacity"
                    min={0.1}
                    max={1}
                    step={0.05}
                    value={opacity[layer.id] ?? 1}
                    onChange={(e) => onOpacity(layer.id, Number(e.target.value))}
                    aria-label={`${layer.label} opacity`}
                  />
                )}
                {visible[layer.id] && (
                  <ul className="legend">
                    {(legends[layer.id] ?? layer.legend).map((item) => (
                      <li key={item.label}>
                        <Swatch item={item} />
                        {item.label}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
        </section>
      ))}
      {layers.length === 0 && <p className="muted">No layers exported yet. Run the pipeline export stage.</p>}
    </aside>
  );
}
