package com.example.autonomuscargoapp.ui.navigation

import androidx.compose.animation.AnimatedContent
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.example.autonomuscargoapp.domain.model.ConnectionStatus
import com.example.autonomuscargoapp.domain.model.UserRole
import com.example.autonomuscargoapp.domain.repository.CargoVehicleRepository
import com.example.autonomuscargoapp.ui.admin.AdminDashboardScreen
import com.example.autonomuscargoapp.ui.admin.AdminViewModel
import com.example.autonomuscargoapp.ui.components.ConnectionSettingsDialog
import com.example.autonomuscargoapp.ui.components.ConnectionStatusBanner
import com.example.autonomuscargoapp.ui.customer.CustomerDashboardScreen
import com.example.autonomuscargoapp.ui.customer.CustomerViewModel

enum class AppNavGraph {
    ROLE_LOGIN,
    CUSTOMER_GRAPH,
    ADMIN_GRAPH
}

@Composable
fun AutonomousCargoNavHost(
    repository: CargoVehicleRepository,
    customerViewModel: CustomerViewModel,
    adminViewModel: AdminViewModel
) {
    var currentGraph by rememberSaveable { mutableStateOf(AppNavGraph.ROLE_LOGIN) }
    var showConnectionDialog by remember { mutableStateOf(false) }

    val connectionStatus by repository.connectionStatus.collectAsState()
    val connectionConfig by repository.connectionConfig.collectAsState()

    AnimatedContent(
        targetState = currentGraph,
        label = "RoleNavigationGraphTransition"
    ) { graph ->
        when (graph) {
            AppNavGraph.ROLE_LOGIN -> {
                RoleSelectionLoginScreen(
                    connectionStatus = connectionStatus,
                    onOpenConnectionSettings = { showConnectionDialog = true },
                    onRoleSelected = { role ->
                        currentGraph = when (role) {
                            UserRole.CUSTOMER -> AppNavGraph.CUSTOMER_GRAPH
                            UserRole.ADMIN -> AppNavGraph.ADMIN_GRAPH
                        }
                    }
                )
            }

            AppNavGraph.CUSTOMER_GRAPH -> {
                CustomerDashboardScreen(
                    viewModel = customerViewModel,
                    onSwitchRole = { currentGraph = AppNavGraph.ROLE_LOGIN }
                )
            }

            AppNavGraph.ADMIN_GRAPH -> {
                AdminDashboardScreen(
                    viewModel = adminViewModel,
                    onSwitchRole = { currentGraph = AppNavGraph.ROLE_LOGIN }
                )
            }
        }
    }

    if (showConnectionDialog) {
        ConnectionSettingsDialog(
            initialConfig = connectionConfig,
            onDismiss = { showConnectionDialog = false },
            onSave = { updated ->
                repository.updateConnectionConfig(updated)
                showConnectionDialog = false
            }
        )
    }
}

/**
 * Gri-Beyaz temalı, köşeli ve yan yana 2 butondan oluşan sade ana ekran.
 */
@Composable
fun RoleSelectionLoginScreen(
    connectionStatus: ConnectionStatus,
    onOpenConnectionSettings: () -> Unit,
    onRoleSelected: (UserRole) -> Unit
) {
    Scaffold(
        containerColor = Color(0xFFF3F4F6)
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .padding(horizontal = 24.dp),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Text(
                text = "OTONOM KARGO",
                style = MaterialTheme.typography.headlineSmall,
                fontWeight = FontWeight.Bold,
                color = Color(0xFF1F2937),
                textAlign = TextAlign.Center
            )

            Spacer(modifier = Modifier.height(16.dp))

            ConnectionStatusBanner(
                status = connectionStatus,
                onOpenSettings = onOpenConnectionSettings
            )

            Spacer(modifier = Modifier.height(24.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(16.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Button(
                    onClick = { onRoleSelected(UserRole.CUSTOMER) },
                    shape = RoundedCornerShape(4.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = Color.White,
                        contentColor = Color(0xFF1F2937)
                    ),
                    border = BorderStroke(1.5.dp, Color(0xFFD1D5DB)),
                    elevation = ButtonDefaults.buttonElevation(defaultElevation = 2.dp),
                    modifier = Modifier
                        .weight(1f)
                        .height(110.dp)
                ) {
                    Text(
                        text = "MÜŞTERİ",
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                        textAlign = TextAlign.Center
                    )
                }

                Button(
                    onClick = { onRoleSelected(UserRole.ADMIN) },
                    shape = RoundedCornerShape(4.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = Color(0xFF374151),
                        contentColor = Color.White
                    ),
                    elevation = ButtonDefaults.buttonElevation(defaultElevation = 2.dp),
                    modifier = Modifier
                        .weight(1f)
                        .height(110.dp)
                ) {
                    Text(
                        text = "ADMİN",
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                        textAlign = TextAlign.Center
                    )
                }
            }
        }
    }
}
