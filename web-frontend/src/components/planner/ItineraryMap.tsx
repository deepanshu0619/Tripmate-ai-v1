import { useMemo } from "react";
import { divIcon, type LatLngBoundsExpression } from "leaflet";
import { MapContainer, Marker, Popup, TileLayer } from "react-leaflet";

import type { PlannerMapLocation } from "../../lib/api";
import "leaflet/dist/leaflet.css";
import "./ItineraryMap.css";

interface ItineraryMapProps {
  locations: PlannerMapLocation[];
  totalStops: number;
  notFoundCount: number;
  lookupErrorCount: number;
}

function markerIcon(number: number) {
  return divIcon({
    className: "itinerary-map-marker-shell",
    html: `<span class="itinerary-map-marker"><i>${number}</i></span>`,
    iconSize: [32, 42],
    iconAnchor: [16, 40],
    popupAnchor: [0, -38],
  });
}

export function ItineraryMap({
  locations,
  totalStops,
  notFoundCount,
  lookupErrorCount,
}: ItineraryMapProps) {
  const bounds = useMemo<LatLngBoundsExpression>(
    () => locations.map(({ latitude, longitude }) => [latitude, longitude]),
    [locations],
  );
  const mapKey = locations
    .map(({ latitude, longitude }) => `${latitude},${longitude}`)
    .join(";");

  return (
    <section className="itinerary-map-card" aria-label="Map of itinerary stops">
      <div className="itinerary-map-heading">
        <div>
          <h3>Places to visit</h3>
          <p>{locations.length} of {totalStops} itinerary place{totalStops === 1 ? "" : "s"} pinned</p>
        </div>
        <span className="itinerary-map-legend">
          <span aria-hidden="true" />
          Itinerary stop
        </span>
      </div>

      <div className="itinerary-map-canvas">
        <MapContainer
          key={mapKey}
          bounds={bounds}
          boundsOptions={{ padding: [36, 36], maxZoom: 14 }}
          touchZoom={true}
          scrollWheelZoom={true}
          aria-label="Interactive map with itinerary pins"
        >
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />
          {locations.map((location, index) => (
            <Marker
              key={`${location.day}-${location.name}-${index}`}
              position={[location.latitude, location.longitude]}
              icon={markerIcon(index + 1)}
              title={`Day ${location.day}: ${location.name}`}
              alt={`Map pin ${index + 1}: ${location.name}`}
            >
              <Popup>
                <strong>Day {location.day}</strong>
                <br />
                {location.name}
              </Popup>
            </Marker>
          ))}
        </MapContainer>
      </div>

      <ol className="itinerary-map-place-list">
        {locations.map((location, index) => (
          <li key={`${location.day}-${location.name}-${index}`}>
            <span className="itinerary-map-place-number">{index + 1}</span>
            <span><strong>Day {location.day}</strong> · {location.name}</span>
          </li>
        ))}
      </ol>
      {(notFoundCount > 0 || lookupErrorCount > 0) && (
        <p className="itinerary-map-note" role="status">
          {notFoundCount > 0
            ? `${notFoundCount} place${notFoundCount === 1 ? "" : "s"} could not be located. `
            : ""}
          {lookupErrorCount > 0
            ? `Map lookup failed for ${lookupErrorCount} place${lookupErrorCount === 1 ? "" : "s"}.`
            : ""}
        </p>
      )}
      {totalStops > 12 && (
        <p className="itinerary-map-note" role="note">
          Showing the first 12 of {totalStops} itinerary stops on the map.
        </p>
      )}
    </section>
  );
}
