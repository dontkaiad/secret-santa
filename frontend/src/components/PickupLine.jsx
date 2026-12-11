import { TEXT } from '../text.js';

const G = TEXT.giftee;

// Where the receiver can pick the parcel up, as the giver typed it: plain text only. It is never a link and
// never goes into the parcel-check address (that one is made from the tracking number alone).
// Shown to the giver (what they entered) and to the receiver (the block "a gift was sent to you").
export default function PickupLine({ value }) {
  return <p className="pickup-line">{`${G.pickupLine} ${value}`}</p>;
}
