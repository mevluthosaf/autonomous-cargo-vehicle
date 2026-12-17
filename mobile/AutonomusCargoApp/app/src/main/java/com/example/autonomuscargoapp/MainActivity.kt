package com.example.autonomuscargoapp

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import com.example.autonomuscargoapp.data.map.SelcukCampusMapLoader
import com.example.autonomuscargoapp.data.repository.SwitchableCargoRepository
import com.example.autonomuscargoapp.ui.admin.AdminViewModel
import com.example.autonomuscargoapp.ui.customer.CustomerViewModel
import com.example.autonomuscargoapp.ui.navigation.AutonomousCargoNavHost
import com.example.autonomuscargoapp.ui.theme.AutonomusCargoAppTheme

class MainActivity : ComponentActivity() {

    // Canlı MQTT (Raspberry Pi 5) ve Simülasyon (Mock) arasında geçiş yapılabilen Repository
    private val cargoRepository: SwitchableCargoRepository by lazy {
        val mapData = SelcukCampusMapLoader.load(applicationContext)
        SwitchableCargoRepository(context = applicationContext, mapData = mapData)
    }

    private val customerViewModel: CustomerViewModel by lazy {
        ViewModelProvider(
            this,
            object : ViewModelProvider.Factory {
                @Suppress("UNCHECKED_CAST")
                override fun <T : ViewModel> create(modelClass: Class<T>): T {
                    return CustomerViewModel(cargoRepository) as T
                }
            }
        )[CustomerViewModel::class.java]
    }

    private val adminViewModel: AdminViewModel by lazy {
        ViewModelProvider(
            this,
            object : ViewModelProvider.Factory {
                @Suppress("UNCHECKED_CAST")
                override fun <T : ViewModel> create(modelClass: Class<T>): T {
                    return AdminViewModel(cargoRepository) as T
                }
            }
        )[AdminViewModel::class.java]
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            AutonomusCargoAppTheme {
                AutonomousCargoNavHost(
                    repository = cargoRepository,
                    customerViewModel = customerViewModel,
                    adminViewModel = adminViewModel
                )
            }
        }
    }

    override fun onDestroy() {
        if (isFinishing) {
            cargoRepository.shutdown()
        }
        super.onDestroy()
    }
}
