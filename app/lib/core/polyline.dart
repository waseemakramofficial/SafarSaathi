/// Decodes a Google encoded polyline (precision 5) into [lat, lng] pairs.
/// Web-safe: uses no bitwise NOT.
List<List<double>> decodePolyline(String encoded) {
  final points = <List<double>>[];
  var index = 0, lat = 0, lng = 0;
  while (index < encoded.length) {
    for (var i = 0; i < 2; i++) {
      var shift = 0, result = 0, b = 0;
      do {
        b = encoded.codeUnitAt(index++) - 63;
        result |= (b & 0x1f) << shift;
        shift += 5;
      } while (b >= 0x20);
      // Not `~(result >> 1)`: on the web, Dart's bitwise NOT returns an unsigned 32-bit
      // value, which corrupts every negative delta (routes going south or west).
      final delta = (result & 1) != 0 ? -((result >> 1) + 1) : (result >> 1);
      if (i == 0) {
        lat += delta;
      } else {
        lng += delta;
      }
    }
    points.add([lat / 1e5, lng / 1e5]);
  }
  return points;
}
