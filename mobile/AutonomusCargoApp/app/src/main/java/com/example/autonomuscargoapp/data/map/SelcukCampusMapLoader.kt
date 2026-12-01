package com.example.autonomuscargoapp.data.map

import android.content.Context
import com.example.autonomuscargoapp.domain.model.CampusStation
import com.example.autonomuscargoapp.domain.model.GeoPoint
import com.example.autonomuscargoapp.domain.model.MapBounds
import com.example.autonomuscargoapp.domain.model.SelcukCampusMapData
import org.json.JSONObject
import kotlin.math.abs

/**
 * app/src/main/assets/selcuk_bisiklet_yollari.json dosyasını org.json.JSONObject ile
 * okuyup bounds, roads, stops (8 gerçek durak) ve routes ("startId->endId") verilerini parse eder.
 */
object SelcukCampusMapLoader {

    private const val ASSET_FILE_NAME = "selcuk_bisiklet_yollari.json"

    @Volatile
    private var cachedMapData: SelcukCampusMapData? = null

    fun load(context: Context): SelcukCampusMapData {
        cachedMapData?.let { return it }

        val jsonString = context.assets.open(ASSET_FILE_NAME)
            .bufferedReader(Charsets.UTF_8)
            .use { it.readText() }

        val root = JSONObject(jsonString)

        // 1. bounds
        val boundsObj = root.getJSONObject("bounds")
        val bounds = MapBounds(
            minLat = boundsObj.getDouble("minLat"),
            maxLat = boundsObj.getDouble("maxLat"),
            minLon = boundsObj.getDouble("minLon"),
            maxLon = boundsObj.getDouble("maxLon")
        )

        // 2. roads
        val roadsArray = root.getJSONArray("roads")
        val roads = ArrayList<List<GeoPoint>>(roadsArray.length())
        for (i in 0 until roadsArray.length()) {
            val segmentArray = roadsArray.getJSONArray(i)
            val polyline = ArrayList<GeoPoint>(segmentArray.length())
            for (j in 0 until segmentArray.length()) {
                val ptObj = segmentArray.getJSONObject(j)
                polyline.add(
                    GeoPoint(
                        latitude = ptObj.getDouble("lat"),
                        longitude = ptObj.getDouble("lon")
                    )
                )
            }
            if (polyline.size >= 2) {
                roads.add(polyline)
            }
        }

        // 3. stops (8 gerçek durak)
        val stopsArray = root.getJSONArray("stops")
        val stops = ArrayList<CampusStation>(stopsArray.length())
        for (i in 0 until stopsArray.length()) {
            val stopObj = stopsArray.getJSONObject(i)
            val id = stopObj.getString("id")
            val name = stopObj.getString("name")
            val lat = stopObj.getDouble("lat")
            val lon = stopObj.getDouble("lon")
            stops.add(
                CampusStation(
                    id = id,
                    name = name,
                    coordinate = GeoPoint(
                        latitude = lat,
                        longitude = lon,
                        label = name
                    )
                )
            )
        }

        // 4. routes ("startId->endId" -> koordinat listesi)
        val routesObj = root.getJSONObject("routes")
        val routes = HashMap<String, List<GeoPoint>>()
        val keysIterator = routesObj.keys()
        while (keysIterator.hasNext()) {
            val key = keysIterator.next()
            val routeArray = routesObj.getJSONArray(key)
            val points = ArrayList<GeoPoint>(routeArray.length())
            for (i in 0 until routeArray.length()) {
                val ptObj = routeArray.getJSONObject(i)
                val point = GeoPoint(
                    latitude = ptObj.getDouble("lat"),
                    longitude = ptObj.getDouble("lon")
                )
                // Ardışık birebir aynı noktaları filtrele
                val last = points.lastOrNull()
                if (last == null ||
                    abs(last.latitude - point.latitude) > 1e-7 ||
                    abs(last.longitude - point.longitude) > 1e-7
                ) {
                    points.add(point)
                }
            }
            if (points.size >= 2) {
                routes[key] = points
            }
        }

        return SelcukCampusMapData(
            bounds = bounds,
            roads = roads,
            stops = stops,
            routes = routes
        ).also { cachedMapData = it }
    }
}
