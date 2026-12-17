package com.example.autonomuscargoapp.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.example.autonomuscargoapp.domain.model.ConnectionState
import com.example.autonomuscargoapp.domain.model.ConnectionStatus
import com.example.autonomuscargoapp.domain.model.MqttConnectionConfig

@Composable
fun ConnectionStatusBanner(
    status: ConnectionStatus,
    onOpenSettings: () -> Unit,
    modifier: Modifier = Modifier
) {
    val dotColor = when (status.state) {
        ConnectionState.CONNECTED_VEHICLE_ONLINE -> Color(0xFF16A34A)
        ConnectionState.CONNECTED_VEHICLE_OFFLINE, ConnectionState.CONNECTING -> Color(0xFFD97706)
        ConnectionState.SIMULATION -> Color(0xFF2563EB)
        ConnectionState.DISCONNECTED, ConnectionState.ERROR -> Color(0xFFDC2626)
    }

    Surface(
        shape = RoundedCornerShape(4.dp),
        color = Color.White,
        border = BorderStroke(1.dp, Color(0xFFD1D5DB)),
        modifier = modifier.fillMaxWidth()
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 12.dp, vertical = 10.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Row(
                modifier = Modifier.weight(1f),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Box(
                    modifier = Modifier
                        .size(10.dp)
                        .clip(CircleShape)
                        .background(dotColor)
                )
                Column {
                    Text(
                        text = status.state.label,
                        style = MaterialTheme.typography.labelLarge,
                        fontWeight = FontWeight.Bold,
                        color = Color(0xFF1F2937)
                    )
                    val subtitle = status.lastError ?: status.brokerLabel
                    if (subtitle.isNotBlank()) {
                        Text(
                            text = subtitle,
                            style = MaterialTheme.typography.labelSmall,
                            color = Color(0xFF6B7280)
                        )
                    }
                }
            }

            OutlinedButton(
                onClick = onOpenSettings,
                shape = RoundedCornerShape(4.dp),
                border = BorderStroke(1.dp, Color(0xFFD1D5DB))
            ) {
                Text("Ayarlar", color = Color(0xFF374151))
            }
        }
    }
}

@Composable
fun ConnectionSettingsDialog(
    initialConfig: MqttConnectionConfig,
    onDismiss: () -> Unit,
    onSave: (MqttConnectionConfig) -> Unit
) {
    var useLiveMqtt by remember(initialConfig) { mutableStateOf(initialConfig.useLiveMqtt) }
    var host by remember(initialConfig) { mutableStateOf(initialConfig.brokerHost) }
    var portText by remember(initialConfig) { mutableStateOf(initialConfig.brokerPort.toString()) }
    var useTls by remember(initialConfig) { mutableStateOf(initialConfig.useTls) }
    var vehicleId by remember(initialConfig) { mutableStateOf(initialConfig.vehicleId) }
    var username by remember(initialConfig) { mutableStateOf(initialConfig.username) }
    var password by remember(initialConfig) { mutableStateOf(initialConfig.password) }
    var validationError by remember { mutableStateOf<String?>(null) }

    AlertDialog(
        onDismissRequest = onDismiss,
        shape = RoundedCornerShape(6.dp),
        containerColor = Color.White,
        title = {
            Text(
                text = "Araç Bağlantı Ayarları (MQTT)",
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold,
                color = Color(0xFF1F2937)
            )
        },
        text = {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = "Canlı Raspberry Pi Bağlantısı",
                            style = MaterialTheme.typography.bodyMedium,
                            fontWeight = FontWeight.SemiBold,
                            color = Color(0xFF1F2937)
                        )
                        Text(
                            text = if (useLiveMqtt) "MQTT Broker (Kampüs Geneli)" else "Yerel Simülasyon (Mock)",
                            style = MaterialTheme.typography.labelSmall,
                            color = Color(0xFF6B7280)
                        )
                    }
                    Switch(
                        checked = useLiveMqtt,
                        onCheckedChange = { useLiveMqtt = it }
                    )
                }

                if (useLiveMqtt) {
                    OutlinedTextField(
                        value = host,
                        onValueChange = { host = it; validationError = null },
                        label = { Text("MQTT Broker Adresi") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth()
                    )

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        OutlinedTextField(
                            value = portText,
                            onValueChange = { portText = it.filter(Char::isDigit).take(5); validationError = null },
                            label = { Text("Port") },
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                            singleLine = true,
                            modifier = Modifier.weight(1f)
                        )
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(4.dp)
                        ) {
                            Text("TLS", style = MaterialTheme.typography.labelMedium)
                            Switch(
                                checked = useTls,
                                onCheckedChange = { checked ->
                                    useTls = checked
                                    if (checked && portText == "1883") portText = "8883"
                                    if (!checked && portText == "8883") portText = "1883"
                                }
                            )
                        }
                    }

                    OutlinedTextField(
                        value = vehicleId,
                        onValueChange = { vehicleId = it; validationError = null },
                        label = { Text("Araç Kimliği (Vehicle ID)") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth()
                    )

                    OutlinedTextField(
                        value = username,
                        onValueChange = { username = it },
                        label = { Text("Kullanıcı Adı (Opsiyonel)") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth()
                    )

                    OutlinedTextField(
                        value = password,
                        onValueChange = { password = it },
                        label = { Text("Şifre (Opsiyonel)") },
                        visualTransformation = PasswordVisualTransformation(),
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth()
                    )
                }

                if (validationError != null) {
                    Text(
                        text = validationError!!,
                        style = MaterialTheme.typography.labelMedium,
                        color = Color(0xFFDC2626)
                    )
                }
            }
        },
        confirmButton = {
            Button(
                onClick = {
                    val port = portText.toIntOrNull()
                    if (useLiveMqtt && (host.isBlank() || port == null || port !in 1..65535 || vehicleId.isBlank())) {
                        validationError = "Geçerli broker adresi, port (1-65535) ve araç ID girin."
                        return@Button
                    }
                    onSave(
                        initialConfig.copy(
                            useLiveMqtt = useLiveMqtt,
                            brokerHost = host.trim().ifBlank { MqttConnectionConfig.DEFAULT_BROKER_HOST },
                            brokerPort = port ?: MqttConnectionConfig.DEFAULT_BROKER_PORT,
                            useTls = useTls,
                            vehicleId = vehicleId.trim().ifBlank { MqttConnectionConfig.DEFAULT_VEHICLE_ID },
                            username = username.trim(),
                            password = password
                        )
                    )
                },
                shape = RoundedCornerShape(4.dp),
                colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF1F2937))
            ) {
                Text("Kaydet & Bağlan")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text("İptal", color = Color(0xFF4B5563))
            }
        }
    )
}
