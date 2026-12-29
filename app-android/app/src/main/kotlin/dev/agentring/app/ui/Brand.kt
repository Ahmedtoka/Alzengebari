package dev.agentring.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import dev.agentring.app.R

val Sea = Color(0xFF0A4F4A)
val Brass = Color(0xFFE6AE45)
private val Clove = Color(0xFF6B2A22)
private val Sail = Color(0xFFF4F7F5)

/** The printed border of a kanga, the Zanzibar cloth that carries a message. */
@Composable
fun KangaStrip(modifier: Modifier = Modifier) {
    Canvas(modifier.fillMaxWidth().height(16.dp).clipToBounds().background(Sea)) {
        val u = size.height / 20f
        fun diamond(cx: Float, w: Float, h: Float, c: Color) = drawPath(
            Path().apply { moveTo(cx, 10 * u - h); lineTo(cx + w, 10 * u); lineTo(cx, 10 * u + h); lineTo(cx - w, 10 * u); close() }, c,
        )
        var x = 0f
        while (x < size.width) {
            diamond(x + 14 * u, 11 * u, 8 * u, Brass)
            diamond(x + 14 * u, 5.5f * u, 4 * u, Clove)
            drawCircle(Sail, 5 * u, Offset(x + 42 * u, 10 * u))
            drawCircle(Sea, 2 * u, Offset(x + 42 * u, 10 * u))
            for (dx in listOf(31, 53)) for (y in listOf(3, 17)) drawCircle(Sail, 1.5f * u, Offset(x + dx * u, y * u))
            x += 56 * u
        }
    }
}

/** The two sails on their sea-green tile. */
@Composable
fun BrandMark(size: Dp, modifier: Modifier = Modifier) {
    Box(modifier.size(size).background(Sea, RoundedCornerShape(size * 0.26f)), contentAlignment = Alignment.Center) {
        Image(painterResource(R.drawable.ic_mark), null, Modifier.size(size * 0.62f))
    }
}

@Composable
fun Wordmark(modifier: Modifier = Modifier) {
    Row(modifier, horizontalArrangement = Arrangement.Center) {
        Text("Alzengebari", style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold)
    }
}
